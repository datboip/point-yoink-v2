# SPDX-License-Identifier: AGPL-3.0-or-later
"""Conservative color-only foreground connected to measured part depth."""
from collections import deque
import cv2
import numpy as np
from track import REGISTRATION_MIN_POINTS
from app2.scan.framing import counted_median


def _color_spread(lab):
    """Per channel, the median and the scaled median distance from it of 8-bit color values (N, 3), as float32: what
    np.median gives for the same values as float32. A median here is a whole or a half number, so the distances from
    it are counted in half steps."""
    a=np.array([counted_median(np.bincount(lab[:,k],minlength=256)) for k in range(3)],np.float32)
    spread=np.array([counted_median(np.bincount(np.abs(2*lab[:,k].astype(np.int32)-int(2*a[k]))))/2 for k in range(3)],np.float32)
    return a,np.maximum(1,1.482602218505602*spread)


def _color_distance(lab,a,spread):
    """np.sum(((lab-a)/spread)**2,axis=2) for an 8-bit picture: each channel's term is read from a table of the 256
    values it can hold, and the three are added in the same order."""
    values=np.arange(256,dtype=np.float32);table=np.stack([((values-a[k])/spread[k])**2 for k in range(3)],1).reshape(256,1,3)
    terms=cv2.LUT(lab,table);out=terms[...,0]+terms[...,1];out+=terms[...,2]
    return out


class ColorSurface:
    def __init__(self):self.history=deque();self.last=None;self.votes=None   # votes: per pixel, how many of history's masks hold it
    def update(self,rgb,depth,part,cal,now,scene=None):
        from app2.scan import preview
        if preview.RGB_CAL is None or part is None or not np.any(part):self.history.clear();self.votes=None;self.last=None;return None
        h,w=rgb.shape[:2];seed=np.zeros((h,w),np.uint8);seen=np.zeros((h,w),np.uint8);bed=np.zeros((h,w),np.uint8)
        v,u=np.nonzero(depth>0);x,y=preview.depth_px_to_rgb(u,v,depth[v,u].astype(float)*.1,cal);finite=np.isfinite(x)&np.isfinite(y);a=np.rint(x[finite]).astype(int);b=np.rint(y[finite]).astype(int);u=u[finite];v=v[finite];inside=(a>=0)&(a<w)&(b>=0)&(b<h);a,b,u,v=a[inside],b[inside],u[inside],v[inside]
        seen[b,a]=1;foreground=part[v,u];seed[b[foreground],a[foreground]]=1;bed[b[~foreground],a[~foreground]]=1
        seeds=cv2.countNonZero(seed)
        if seeds<REGISTRATION_MIN_POINTS or cv2.countNonZero(bed)<REGISTRATION_MIN_POINTS:return None
        measured_background=bed.copy()
        pitch=max(1,round(max(w/depth.shape[1],h/depth.shape[0])));kernel=np.ones((2*pitch+1,2*pitch+1),np.uint8)
        if scene is not None:
            # Depth often sees only white mat dots, not the dark mat between
            # them. Train the background color on the independently measured
            # bed footprint too, excluding the observed part silhouette.
            plane=scene.get('bed_plane') or {};center=plane.get('center_mm');radius=plane.get('radius_mm')
            if center is None or radius is None:return None
            from app2.scan.rim import basis
            from scanner.bed import HINT_APART_DEG
            x,y=basis(plane['normal']);a=np.radians(np.arange(0,360,HINT_APART_DEG));P=np.asarray(center)+radius*(np.cos(a)[:,None]*x+np.sin(a)[:,None]*y)
            if np.any(P[:,2]<=0):return None
            u0=P[:,0]*cal[0]/P[:,2]+cal[2];v0=P[:,1]*cal[1]/P[:,2]+cal[3];px,py=preview.depth_px_to_rgb(u0,v0,P[:,2],cal)
            if not np.isfinite(px).all() or not np.isfinite(py).all():return None
            area=np.zeros((h,w),np.uint8);cv2.fillPoly(area,[np.rint(np.column_stack([px,py])).astype(np.int32)],1)
            contours,_=cv2.findContours(cv2.dilate(seed,kernel),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);cv2.drawContours(area,contours,-1,0,cv2.FILLED)
            if cv2.countNonZero(area)<REGISTRATION_MIN_POINTS:return None
            bed=area
        # the LAB picture stays 8-bit: its medians are counted and its color distances read from tables (the same
        # float32 numbers as working on the whole picture in float32, in a fraction of the time)
        lab=cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB);seeded=seed.view(bool)
        a,fs=_color_spread(lab[seeded]);b,bs=_color_spread(lab[bed.view(bool)])
        # Require independent color contrast. When colors overlap, report an
        # unknown silhouette instead of filling background from a depth hull.
        if np.linalg.norm((a-b)/np.maximum(fs,bs))<3:return None
        df=_color_distance(lab,a,fs);db=_color_distance(lab,b,bs);candidate=(df<db)&(df<=3**2*lab.shape[2])
        # A measured background return is stronger evidence than color
        # similarity. Close only the projection sampling gaps, and keep these
        # pixels out of the connected foreground. Otherwise a gray turntable
        # can join a gray part and its missing depth gets mislabeled as an arm.
        background=cv2.dilate(measured_background,kernel).view(bool)
        foreground=cv2.dilate(seed,kernel).view(bool)
        candidate[background&~foreground]=False
        count,labels,stats,_=cv2.connectedComponentsWithStats(candidate.view(np.uint8),8)
        touched=np.zeros(count,bool);touched[labels[seeded]]=True;touched[0]=False;mask=touched[labels]   # the components a seed pixel lies in
        from app2.scan.preview import Composer
        self.history.append((now,mask));left=[]
        while self.history and now-self.history[0][0]>Composer.COVER_S:left.append(self.history.popleft()[1])
        # the count of masks holding each pixel follows the history: the new mask is added and the ones that left are
        # taken off, instead of adding up every mask of the last seconds on each frame. It starts over from the masks
        # themselves after the history was emptied or when the picture's size is another one.
        if self.votes is not None and self.votes.shape==mask.shape:
            self.votes+=mask
            for gone in left:self.votes-=gone
        else:self.votes=None
        from scanner.bed import ACCEPT_HITS
        if len(self.history)<ACCEPT_HITS:return None
        if self.votes is None:self.votes=np.sum([m for _,m in self.history],axis=0,dtype=np.uint16)
        stable=mask&(self.votes>len(self.history)/2)
        # Allow projection sampling gaps of one depth pixel, not a large
        # dilation that would hide the missing arm.
        seen=cv2.dilate(seen,kernel)
        missing=stable&~seen.view(bool);pixels=int(np.count_nonzero(missing))
        if pixels>1.5*seeds:self.last=None;return None   # more 'missing part' than measured part: the room matched the part's color, not a part
        self.last=dict(pixels=pixels,mask=missing,part_mask=stable)
        return self.last
