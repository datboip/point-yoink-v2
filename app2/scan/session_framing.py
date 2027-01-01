# SPDX-License-Identifier: AGPL-3.0-or-later
"""Worker-owned scene guides and explicit framing actions for ScanSession."""
import copy
import math
import numpy as np
from app2.scan.preview import Composer
from app2.scan.framing import Framing,analyze
from app2.scan.depth_footprint import DepthFootprint,assess
from app2.scan.range_guide import from_scene,SteadyGuide,setup_check

DIM_DOTS_AFTER_S=5.0       # a learned bed not found for this long before Start: say what may help
DIM_DOTS_HINT='Finding the bed. If the dots look dark, raise IR gain.'
REPEATS_HINT='The dots of this bed repeat. Press Learn bed once more.'
LOST_BED_HINT='Finding the bed. Keep some bed dots in view, or pick Freehand.'


class FramingSession:
    def _ensure_framing(self):
        if not hasattr(self,'framer'):
            self.framer=Framing(Composer.COVER_S);self.depth_footprint=DepthFootprint(Composer.COVER_S);self.guide_hold=SteadyGuide(Composer.COVER_S)
            self.framing_view=None;self.scene_setup=None;self.frame_range_undo=None
    def _reset_framing(self,preserve_undo=False):
        self._ensure_framing();undo=self.frame_range_undo if preserve_undo else None
        self.framer.reset();self.depth_footprint.reset();self.guide_hold=SteadyGuide(Composer.COVER_S)
        self.framing_view=None;self.scene_setup=None;self.frame_range_undo=undo;self._overlay_last=None;self._last_framing_geo=None
    def _frame_geometry(self):
        live=getattr(self,'_bed_live',None) or {}
        # A bed held from an earlier look stands in for a missed one only before Start: a scanner moved by hand while a
        # side records has left the place that bed was seen in.
        held=live.get('placed') and not getattr(self,'recording',False)
        if (live.get('bed_seen') or held) and live.get('geo') is not None:return live['geo']
        geo=getattr(self,'_overlay_last',None)
        if geo is not None:self._last_framing_geo=geo;return geo
        evidence=getattr(self,'mode_evidence',{})
        mode=evidence.get('mode')
        if mode!=getattr(self,'scan_mode','near'):return getattr(self,'_last_framing_geo',None)
        rows=evidence.get('frames') or []
        for row in reversed(rows):
            plane=row.get(mode,{}).get('plane')
            if plane:
                rim=plane.get('radius_mm')
                if plane.get('outline') and plane.get('x_axis') is not None:
                    from scanner.bed import Outline
                    outline=Outline.from_json(plane['outline'],rim)
                    rim=outline.radius if outline.centred_circle else outline.placed(np.asarray(plane['x_axis']))
                self._last_framing_geo=(np.asarray(plane['normal']),plane['offset_mm'],np.asarray(plane['center']) if plane.get('center') is not None else None,rim)
                return self._last_framing_geo
        return getattr(self,'_last_framing_geo',None)
    def _bed_in_use(self):
        """A learned bed is what this project scans on (not freehand, and not while another bed is being learned)."""
        bed=getattr(self,'bed',None)
        return getattr(bed,'bed',None) is not None and not getattr(bed,'freehand',False) and not getattr(bed,'learning',False)
    def _finding_hint(self,missing,now):
        """The words while the bed is being found. After DIM_DOTS_AFTER_S without a learned bed before Start they add what
        may help: IR gain when it is under the step this scanner starts at (the dots may be too dark to see), else the
        dots in view or Freehand. Covered dots and dots outside the picture look the same from here, so the words claim
        neither. Words only, the gain stays where it was set."""
        from scanner.bed import needs_codes
        if missing and needs_codes(getattr(getattr(self,'bed',None),'bed',None)):return REPEATS_HINT
        if not missing or getattr(self.source,'kind',None)=='replay':self._bed_missing_since=None;return 'Finding the bed'
        since=getattr(self,'_bed_missing_since',None)
        if since is None:since=self._bed_missing_since=now
        if now-since<=DIM_DOTS_AFTER_S:return 'Finding the bed'
        gain=getattr(self,'gain',None)
        if not isinstance(gain,int):return LOST_BED_HINT
        model=getattr(self,'model',None);usual=getattr(self,'_usual_gain',None)
        if usual is None or usual[0]!=model:
            from app2.scan import profiles
            from app2.scan.scan_mode import device_controls
            usual=self._usual_gain=(model,device_controls(model).get('gain',profiles.DEFAULT.gain))
        return DIM_DOTS_HINT if gain<usual[1] else LOST_BED_HINT
    def _range_waits_for_bed(self):
        """Auto range keeps the Range it set with the bed in view while that bed is out of the picture before Start:
        everything in view then is not the part."""
        return bool(getattr(self,'_bed_missing',False) and getattr(self,'_bed_framing_ready',False))
    def _measure_scene(self,fr):
        self._ensure_framing()
        ir=fr.irl
        if getattr(self.source,'kind',None)=='replay' and not np.any(ir):ir=None
        geo=self._frame_geometry()
        # The learned bed is not in this picture: what is in view is not shown as the part.
        self._bed_missing=geo is None and not getattr(self,'recording',False) and self._bed_in_use()
        scene=analyze(fr.depth,self.cal,geo,(self.near,self.far),ir=ir)
        return assess(scene,fr.depth,self.depth_footprint.update(fr.depth,scene,fr.t),ir)
    def _update_scene(self,fr,scene):
        self._ensure_framing()
        # Auto range may have changed since the geometry was measured.
        lo,hi=sorted((self.near,self.far));inside=(fr.depth>0)&(fr.depth*.1>=lo)&(fr.depth*.1<=hi)
        scene['kept_part_pixels']=int((inside&scene['mask']).sum());scene['background_pixels']=int((inside&~scene['mask']).sum())
        scene['cut_off']=bool(scene['range_mm'] is not None and (scene['range_mm'][0]<lo or scene['range_mm'][1]>hi))
        guide=from_scene(fr.depth,getattr(self,'scan_mode','near'),scene,getattr(self,'range_profile',None));missing=getattr(self,'_bed_missing',False)
        if missing:guide.update(finding_bed=True,center_mm=None)    # no part is known, so it has no distance
        self.range_guide=self.guide_hold.update(guide,fr.t)
        self.framing_view=self.framer.update(scene,self.range_guide,fr.t,automatic=not self.recording and not self.bed.learning)
        if scene['source']=='part':self._bed_framing_ready=True
        self.framing_view['finding_bed']=missing or not getattr(self,'_bed_framing_ready',False)
        self.framing_view['rim']=(getattr(self,'_bed_live',None) or {}).get('rim')
        composer=getattr(self,'composer',None)
        observation=getattr(self,'_bed_live',None) or {}
        if composer is not None and getattr(composer,'color_angle_enabled',False):
            from app2.scan.preview import RGB_CAL,Composer
            age=fr.t-observation.get('t',float('-inf'))
            geo=observation.get('geo')
            if geo is not None and observation.get('source')=='top dots' and 0<=age<Composer.COVER_S:
                composer.color_observer.anchor(getattr(self.bed,'bed',None),RGB_CAL,geo[:3],Composer.COVER_S-age)
            elif geo is None or getattr(self.bed,'bed',None) is None:composer.color_observer.clear()

        self.framing_view['range_test']=getattr(self,'_range_sweep',None) is not None
        hint=self._finding_hint(missing,fr.t)
        if self.framing_view['finding_bed']:self.framing_view['hint']=hint;self.framing_view['rect']=None
        if missing:self.framing_view['state']='finding the bed'     # never 'framed': the page leaves the hint out then
        if getattr(getattr(self,'no_depth',None),'state',''):       # nothing to find a bed or a part in
            from app2.scan.no_depth import SHORT
            self.framing_view['hint']=SHORT;self.framing_view['rect']=None
        rows=getattr(self,'mode_evidence',{}).get('frames') or []
        matched=rows[-1].get(self.scan_mode,{}) if rows else {}
        dots=matched.get('inliers') if matched.get('bed_fit') else None
        self.scene_setup=setup_check(scene,guide,dots,steady=self.framer.steady)
        return dict(framing=copy.deepcopy(self.framing_view),guide_depth=np.where(scene['mask'],fr.depth,0) if scene['source']=='part' else None)
    def reframe(self):self._post(self._reframe)
    def _reframe(self):
        if self.recording or self.busy or self.building:return
        self._reset_framing(preserve_undo=True);self._emit_state(force=True)
    def use_frame_range(self):self._post(self._use_frame_range)
    def _use_frame_range(self):
        self._ensure_framing()
        if self.framer.union is None or self.framer.union['source']!='part' or self.recording or self.busy or self.building:return
        from app2.scan.assist import RANGE_STEP_MM
        a,b=self.framer.union['range_mm'];previous=(self.near,self.far,self.auto_range)
        self._set(near=math.floor(a/RANGE_STEP_MM)*RANGE_STEP_MM,far=math.ceil(b/RANGE_STEP_MM)*RANGE_STEP_MM,auto_range=False)
        self.frame_range_undo=previous;self._emit('range',(self.near,self.far));self._emit_state(force=True)
    def undo_frame_range(self):self._post(self._undo_frame_range)
    def _undo_frame_range(self):
        self._ensure_framing()
        if self.frame_range_undo is None or self.recording or self.busy or self.building:return
        near,far,automatic=self.frame_range_undo;self.frame_range_undo=None
        self._set(near=near,far=far,auto_range=automatic);self._emit('range',(near,far));self._emit_state(force=True)
    def switch_camera_match(self):self._post(self._switch_camera_match)
    def _switch_camera_match(self):
        mode=getattr(self,'mode_evidence',{}).get('mode')
        if mode not in ('near','far') or mode==self.scan_mode or self.recording or self.busy or self.building or self.bed.learning:return
        side=self.picked
        if side is not None and side.frames:
            self._save(side);self.host.release();self.picked=None
            self._set_scan_mode(mode);self._new_side()
        else:self._set_scan_mode(mode)
        self._emit_state(force=True)
