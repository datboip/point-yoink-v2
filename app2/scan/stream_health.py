# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hold evidence of regular depth dropouts without diagnosing hardware, and notice a color stream that went silent."""
import threading
from collections import deque
import numpy as np


class StreamHealth:
    def __init__(self,window):
        self.samples=deque(maxlen=window);self.warning='';self.evidence=None;self.until=-np.inf;self.gap_note=None
    def add(self,t,valid):
        self.samples.append((float(t),int(valid)))
        if t>self.until:self.warning='';self.evidence=None
        # Four events give three independent periods. Two periods can agree by
        # chance in a short, uneven PC stream.
        if len(self.samples)<4:return self.warning
        a=np.array(self.samples);dt=np.diff(a[:,0]);positive=dt[dt>0]
        if not len(positive):return self.warning
        cadence=float(np.median(positive));mad=float(np.median(np.abs(positive-cadence)))
        jitter=1.482602218505602*mad
        a=a[a[:,0]>=t-self.samples.maxlen*cadence]
        if len(a)<4:return self.warning
        dt=np.diff(a[:,0])
        gaps=np.flatnonzero(dt>cadence+max(cadence,3*jitter))+1
        level=a[:,1];q=np.median(level[level>0]) if np.any(level>0) else 0
        floor=np.sqrt(max(q,1));pulses=np.flatnonzero((level<floor)&np.r_[True,level[:-1]>=floor])
        for kind,events in (('delivery gaps',gaps),('near-empty depth',pulses)):
            if len(events)<4:continue
            times=a[events,0];periods=np.diff(times);period=float(np.median(periods))
            # Event timing is quantized by one frame. Half a frame is the phase
            # uncertainty. Use the smaller of that and observed 3-sigma jitter.
            tolerance=min(cadence/2,max(np.finfo(float).eps*max(abs(t),1)*len(a),3*jitter))
            residual=times-(times[0]+np.arange(len(times))*period)
            if period>cadence and np.max(np.abs(residual))<=tolerance and kind=='delivery gaps':
                # Late frames with full depth are not depth loss (seen live: one late frame every ~2.8 s). Log only.
                if self.gap_note is None:self.gap_note=dict(kind=kind,period_s=period,cadence_s=cadence,jitter_s=jitter,events=len(events),valid_pixels=int(valid),median_valid_pixels=float(q))
                continue
            if period>cadence and np.max(np.abs(residual))<=tolerance:
                self.warning='Depth is dropping in a repeating pattern. Pause and check the stream.'
                self.evidence=dict(kind=kind,period_s=period,cadence_s=cadence,jitter_s=jitter,phase_tolerance_s=tolerance,
                                   events=len(events),valid_pixels=int(valid),median_valid_pixels=float(q))
                self.until=float(times[-1])+self.samples.maxlen*cadence;break
        return self.warning


class ColorWatch:
    """A color stream that stays open but sends no picture while depth frames keep arriving (seen live on a RANGE after
    USB errors on the color camera). depth(t) and color(t, gen) take the arrival times. depth() answers 'restart' when
    the color stream should be opened again: after `stall` s of silence (`first` s while no picture has come on this
    connection yet), then with a longer wait after each restart, at most `tries` times; then 'stuck', once. `steady` s
    of pictures earn the tries back, but a connection never gets more than `total` restarts, however they are spaced.
    A stand-still of depth itself is not counted as color silence.
    Each stream that is opened has a number, gen: a picture of a stream that is being replaced is left out. With its
    answer depth() leaves two facts: never (no picture has come on this connection) and again (this stall was already
    answered). The depth reader, the color reader and the thread that opens the stream again all call in: one lock."""
    GAP_S=1.5                               # depth frames further apart than this: the whole stream stood still

    def __init__(self,stall=3.,first=8.,tries=3,steady=60.,total=6):
        self.stall,self.first,self.tries,self.steady,self.total=float(stall),float(first),int(tries),float(steady),int(total)
        self.lock=threading.Lock();self.gen=0;self.start()

    def start(self):                        # a new connection
        with self.lock:
            self.t=self.depth_t=self.back_t=None;self.tried=self.restarts=0;self.gen+=1
            self.seen=self.busy=self.down=self.stuck=self.never=self.again=False

    def restarted(self):                    # the color stream was opened again: its silence counts from the next depth frame
        with self.lock:self.t=None;self.busy=False

    def color(self,t,gen=None):
        """A picture arrived from stream `gen` (None: the current one). True when it is the first one after a restart or
        after giving up (to say so once), None when it came from a stream that is being replaced."""
        with self.lock:
            if gen is not None and gen!=self.gen:return None
            back=self.down;self.t=t;self.seen=True;self.down=self.stuck=False
            if back:self.back_t=t
            elif self.tried and self.back_t is not None and t-self.back_t>=self.steady:self.tried=0
            return back

    def depth(self,t):
        with self.lock:
            if self.t is None or self.depth_t is None or t-self.depth_t>self.GAP_S:self.t=t if self.t is None else max(self.t,t)
            self.depth_t=t
            if self.busy or self.stuck or t-self.t<max(self.stall if self.seen else self.first,self.stall*(self.tried+1)):return None
            self.never=not self.seen;self.again=self.down;self.down=True
            if self.tried>=self.tries or self.restarts>=self.total:self.stuck=True;return 'stuck'
            self.tried+=1;self.restarts+=1;self.gen+=1;self.busy=True;return 'restart'
