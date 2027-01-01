# SPDX-License-Identifier: AGPL-3.0-or-later
"""Live resource details and limits for the next processing job."""
import math,time
from PySide6.QtCore import Qt,QTimer,QPointF,QPoint,QRect,QRectF,QEvent
from PySide6.QtGui import QColor,QFont,QPainter,QPainterPath,QPen
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QSlider,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QWidget,QScrollArea,QTabWidget,QFrame,QGridLayout
from scanner.stages import resources,runner
from app2.qt.theme import ui_font,T
from app2.qt.widgets import button


def gib(value):return value/(1<<30)


WHOLE,OWN='#5b9df0','#4cc86a'                # the two lines: the whole PC (the app's blue) and PointYoink (its green)


class UsageGraph(QLabel):
    def __init__(self,parent=None):
        super().__init__(parent);self.setMinimumHeight(132);self.series=[]
        self.floor=100.;self.unit=''           # the top of the scale (a percent for CPU, GPU and RAM; frames per second for the scanner)
        self.setAccessibleName('Live resource graph')
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box=QRectF(self.rect()).adjusted(.5,.5,-.5,-.5)
        p.setPen(QPen(QColor(T['line']),1));p.setBrush(QColor(T['well']));p.drawRoundedRect(box,9,9)   # the well behind pictures, with a card's corners
        left,top,width,height=12,14,max(1,self.width()-24),max(1,self.height()-28)
        high=max([self.floor]+[max(v) for v,_ in self.series if v])
        p.setPen(QPen(QColor(T['line']),1))
        for part in (.25,.5,.75):p.drawLine(QPointF(left,top+height*part),QPointF(left+width,top+height*part))
        for values,color in self.series:
            if len(values)<2:continue
            path=QPainterPath()
            for i,value in enumerate(values):
                point=QPointF(left+i*width/max(1,len(values)-1),top+height-min(high,max(0,value))*height/high)
                if i:path.lineTo(point)
                else:path.moveTo(point)
            p.setPen(QPen(QColor(color),2));p.setBrush(Qt.BrushStyle.NoBrush);p.drawPath(path)
        p.setPen(QColor(T['ink3']));p.setFont(ui_font(10))
        p.drawText(left+4,top+11,'%g%s'%(round(high),self.unit or '%'));p.drawText(left+4,top+height-3,'0')


class Key(QWidget):
    """What a line in the graph is: a dot in its color and a word."""
    def __init__(self,color,text,parent=None):
        super().__init__(parent);self.color=color;row=QHBoxLayout(self);row.setContentsMargins(14,0,0,0);row.setSpacing(0)
        self.words=QLabel(text);self.words.setProperty('role','hint');row.addWidget(self.words)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(self.color))
        p.drawEllipse(QPointF(5,self.height()/2+1),4,4)


NAMES={'SCANNER':'Scanner'}                    # the tile says SCANNER in capitals; a title does not shout
# Its own window, drawn with the app's own parts (2026-12-04: "its a bit diff from what we normally got"): the app's colors, cards,
# hint text and buttons, and sliders in the app's blue instead of the desktop's orange.
STYLE=('QDialog {background:%(panel)s;color:%(ink)s;} QLabel {color:%(ink)s;} QLabel[role="hint"] {color:%(ink2)s;} QLabel[role="section"] {color:%(ink2)s;font-weight:600;}'
       'QFrame#LimitsCard {background:%(raised)s;border:1px solid %(line)s;border-radius:9px;} QFrame#LimitsCard QLabel {background:transparent;}'
       'QSlider::groove:horizontal {height:4px;background:%(line)s;border-radius:2px;} QSlider::sub-page:horizontal {background:%(accent)s;border-radius:2px;}'
       'QSlider::handle:horizontal {width:14px;height:14px;margin:-6px 0;border-radius:7px;background:%(ink)s;border:1px solid %(panel)s;}'
       'QSlider::sub-page:horizontal:disabled {background:%(ink3)s;} QSlider::handle:horizontal:disabled {background:%(ink3)s;}'
       'QTableWidget {background:%(well)s;color:%(ink)s;border:1px solid %(line)s;border-radius:6px;gridline-color:%(line)s;} QHeaderView::section {background:%(raised)s;color:%(ink2)s;border:none;border-bottom:1px solid %(line)s;padding:4px 8px;}'
       'QTabWidget::pane {border:none;border-top:1px solid %(line)s;} QTabBar::tab {background:transparent;color:%(ink2)s;padding:7px 14px;border:none;border-bottom:2px solid transparent;}'
       'QTabBar::tab:selected {color:%(ink)s;border-bottom-color:%(accent)s;} QTabBar::tab:hover {color:%(ink)s;}')%T


class ResourcePanel(QDialog):
    def __init__(self,tile,parent=None,sampler=None):
        super().__init__(parent);self.tile=tile;self.sampler=sampler;name=NAMES.get(tile,tile)
        self.setWindowTitle(name+' details');self.size_wanted=(780,1020) if tile=='SCANNER' else (520,640);self.resize(*self.size_wanted)   # the scanner's Motion tab is wide and tall enough not to scroll
        self.setObjectName('ResourceDetails_'+tile)
        self.setStyleSheet(STYLE)
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,14);outer.setSpacing(12)
        self.body_scroll=QScrollArea(); self.body_scroll.setWidgetResizable(True); self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.tabs=None;self.motion_tab=None;self.motion_scroll=None
        if tile=='SCANNER':
            # One panel for the scanner: use and limits, and the Wi-Fi motion stream beside it (View > Scanner motion opens the second tab)
            self.tabs=QTabWidget();self.tabs.setDocumentMode(True);self.tabs.addTab(self.body_scroll,'Status');outer.addWidget(self.tabs,1)
            motion=getattr(parent,'motion_panel',None)
            if isinstance(motion,QWidget) and getattr(parent,'has_motion',lambda:True)():   # no Motion tab for a scanner without Wi-Fi
                self.motion_tab=motion;scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QScrollArea.Shape.NoFrame);self.motion_scroll=scroll
                scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);scroll.setWidget(motion);motion.show()
                self.tabs.addTab(scroll,'Motion')
                if hasattr(motion,'raw_toggle'):motion.raw_toggle.toggled.connect(self.motion_resized)
            self.tabs.tabBar().setDrawBase(False);self.tabs.tabBar().setVisible(self.tabs.count()>1)   # one tab alone is just a stray button above the title (user, 2026-12-04)
        else:outer.addWidget(self.body_scroll,1)
        body=QWidget(); layout=QVBoxLayout(body); layout.setContentsMargins(22,18,22,4); layout.setSpacing(8); self.body_scroll.setWidget(body)
        self.setMinimumSize(390,280)
        def hint(text=''):
            lab=QLabel(text);lab.setWordWrap(True);lab.setProperty('role','hint');return lab
        title=QLabel(name if tile=='SCANNER' else name+' use and limits');title.setFont(ui_font(18,QFont.Weight.DemiBold));layout.addWidget(title)
        self.current=QLabel();self.current.setWordWrap(True);self.current.setFont(ui_font(14));layout.addWidget(self.current)
        self.accounting=hint();layout.addWidget(self.accounting);layout.addSpacing(4)
        self.facts=QFrame();self.facts.setObjectName('LimitsCard');self.fact_grid=QGridLayout(self.facts);self.fact_grid.setContentsMargins(14,10,14,10);self.fact_grid.setHorizontalSpacing(18);self.fact_grid.setVerticalSpacing(6);self.fact_grid.setColumnStretch(1,1)
        self.fact_labels=[];self.facts.hide();layout.addWidget(self.facts)       # the scanner's few facts as a small table (they were three gray lines of text)
        self.graph=UsageGraph(self);layout.addWidget(self.graph)
        keys=QHBoxLayout();keys.setSpacing(16);self.key_whole=Key(WHOLE,'Whole PC');self.key_own=Key(OWN,'PointYoink');keys.addWidget(self.key_whole);keys.addWidget(self.key_own)
        self.legend=hint('Last two minutes')
        if tile=='SCANNER':keys.addWidget(self.legend,1)            # a sentence about the frame rate: it wraps, and has the row to itself
        else:self.legend.setWordWrap(False);keys.addStretch(1);keys.addWidget(self.legend)
        layout.addLayout(keys)
        self.average=hint();layout.addWidget(self.average)
        self.mode=QComboBox();self.mode.addItem('Auto (recommended)','auto');self.mode.addItem('Manual','manual')
        self.mode.setCurrentIndex(0 if resources.limit_options()['mode']=='auto' else 1)
        self.controls=[];self.values={};self.value_labels={};self.number_labels={}
        if tile!='SCANNER':
            layout.addSpacing(10);head=QLabel('Limits for the next build');head.setProperty('role','section');layout.addWidget(head)
            card=QFrame();card.setObjectName('LimitsCard');grid=QGridLayout(card);grid.setContentsMargins(14,12,14,12);grid.setHorizontalSpacing(12);grid.setVerticalSpacing(10)
            grid.addWidget(QLabel('Set by'),0,0);grid.addWidget(self.mode,0,1,1,2);grid.setColumnStretch(1,1)
            maximum=max(1,resources.memory_max_gb());cores=max(1,math.floor(resources.cpu_count()*.8))
            settings=resources.load();options=resources.limit_options()
            limits=[('memory','RAM budget',maximum,round(settings['memory_gb']),' GiB'),
                ('threads','CPU threads',cores,options.get('cpu_threads') or max(1,math.floor(resources.cpu_count()*settings['cpu_percent']/100)),''),
                ('gpu','GPU jobs at once',2,options['gpu_jobs'],'')]
            for at,(key,words,high,value,unit) in enumerate(limits,1):
                label=QLabel(words);self.value_labels[key]=label;grid.addWidget(label,at,0)
                slider=QSlider(Qt.Orientation.Horizontal);slider.setRange(1,high);slider.setValue(value);slider.setObjectName('resource_limit_'+key)
                number=QLabel();number.setProperty('role','value');number.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                number.setMinimumWidth(number.fontMetrics().horizontalAdvance('%d%s'%(high,unit))+10);self.number_labels[key]=number
                self.values[key]=slider;slider.valueChanged.connect(lambda n,lab=number,u=unit:lab.setText('%d%s'%(n,u)))
                number.setText('%d%s'%(slider.value(),unit));grid.addWidget(slider,at,1);grid.addWidget(number,at,2);self.controls.append(slider)
            layout.addWidget(card)
            self.fusion_table=QTableWidget(0,3);self.fusion_table.setHorizontalHeaderLabels(['Build step','Planned video memory','Last peak']);self.fusion_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);self.fusion_table.setMaximumHeight(150);self.fusion_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            self.fusion_table.verticalHeader().hide();self.fusion_table.setVisible(False);layout.addWidget(self.fusion_table)
            self.gpu_note=hint();layout.addWidget(self.gpu_note)
            self.save=button('Save limits',kind='primary');self.save.clicked.connect(self.save_limits)   # added below, outside the scroll: it was half hidden (2.0.8)
            self.note=hint('Running jobs keep their current limits. A lower limit waits for them to finish.');layout.addWidget(self.note)
            self.mode.currentIndexChanged.connect(self.update_mode);self.update_mode()
        else:
            self.mode.hide();self.note=hint('Link details appear only while this app is connected.'+(' Motion has its own tab and connects by itself over Wi-Fi.' if self.motion_tab is not None else ''));layout.addWidget(self.note)
        layout.addStretch(1)                   # the text stays together at the top (the Scanner window spread four lines over its whole height)
        foot=QHBoxLayout();foot.setContentsMargins(22,0,22,0);foot.setSpacing(8);foot.addStretch(1)
        self.open_scan=button('Open the Scan page',kind='primary');self.open_scan.setMinimumHeight(34);self.open_scan.clicked.connect(self.go_scan);self.open_scan.hide();foot.addWidget(self.open_scan)
        self.close_button=button('Close');self.close_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.close_button.clicked.connect(self.close);foot.addWidget(self.close_button)
        if getattr(self,'save',None) is not None:foot.addWidget(self.save)
        for b in [self.close_button]+([self.save] if getattr(self,'save',None) is not None else []):b.setMinimumHeight(34);b.setMinimumWidth(110)
        outer.addLayout(foot)
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(1000);self.refresh()
        if self.tabs is not None:self.tabs.currentChanged.connect(self.size_for_tab);self.size_for_tab()
        self._fit_gpu_controls()

    def event(self,event):
        if event.type()==QEvent.Type.ShortcutOverride and event.key()==Qt.Key.Key_Escape:
            event.accept();return True
        return super().event(event)

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:
            self.close();event.accept();return
        super().keyPressEvent(event)

    def _fit_gpu_controls(self):
        if self.tile=='SCANNER':return
        from app2.builder.backend_notes import cuda_available
        usable=cuda_available() is not False
        self.values['gpu'].setVisible(usable);self.value_labels['gpu'].setVisible(usable);self.number_labels['gpu'].setVisible(usable)
        self.fusion_table.setVisible(usable and self.tile=='GPU' and self.fusion_table.rowCount()>0)     # an empty table was three headers over nothing
        if not usable:self.gpu_note.setText('Builds run on the CPU.')

    def showEvent(self,event):
        super().showEvent(event)
        if not getattr(self,'_fitted',False):QTimer.singleShot(0,self.fit_window)     # once: fitted before showing, it does not move again

    def fit_window(self):
        parent=self.parentWidget()
        if parent is None:return
        available=QRect(parent.mapToGlobal(QPoint(0,0)),parent.size()).adjusted(12,12,-12,-12)
        if self.screen() is not None:available=available.intersected(self.screen().availableGeometry().adjusted(12,12,-12,-12))
        self.resize(min(self.size_wanted[0],available.width()),min(max(self.size_wanted[1],self.height_needed()),available.height()))
        self.move(available.center()-self.rect().center());self._fitted=True

    def set_facts(self,rows):
        """The card of name and value rows on the scanner's Status tab; no rows hides it."""
        while len(self.fact_labels)<len(rows):
            at=len(self.fact_labels);name=QLabel();name.setProperty('role','hint');value=QLabel();value.setWordWrap(True)
            self.fact_grid.addWidget(name,at,0,Qt.AlignmentFlag.AlignTop);self.fact_grid.addWidget(value,at,1);self.fact_labels.append((name,value))
        for i,(name,value) in enumerate(self.fact_labels):
            name.setVisible(i<len(rows));value.setVisible(i<len(rows))
            if i<len(rows):name.setText(rows[i][0]);value.setText(rows[i][1])
        self.facts.setVisible(bool(rows));self.accounting.setVisible(not rows)

    def go_scan(self):
        """The live numbers only exist while the Scan page streams: one button takes the user there (user, 2026-12-04)."""
        window=self.parentWidget();self.close()
        # With no project open the Scan page has nothing behind it: start a scan first, as the Scan tab does (2026-12-07,
        # "open scan page loads to a dead page": black cameras, no Start button).
        if getattr(window,'session',None) is None and not getattr(window,'imported_project',None) and hasattr(window,'start_session'):
            window.start_session(project=None,last=False)
        if hasattr(window,'show_step'):window.show_step(0)

    def size_for_tab(self,*_):
        """The scanner's first tab is a few lines and a small graph: it is no longer drawn in the Motion tab's big window (user, 2026-12-04: "very naked, why so much blank")."""
        if self.tile!='SCANNER':return
        motion=self.tabs.currentWidget() is not self.body_scroll
        tall=1020
        if motion and self.motion_tab is not None:      # as tall as the Motion page is right now (its raw numbers open and close)
            tall=self._motion_height()
        self.size_wanted=(780,tall) if motion else (520,300)
        if self.isVisible():self.fit_window()

    def motion_resized(self,*_):
        """The Motion page grew or shrank (Show the raw numbers): the window follows from its top edge, it does not jump to the middle again."""
        if self.tabs is None or self.tabs.currentWidget() is self.body_scroll or self.motion_tab is None:return
        # one resize per burst of clicks: every toggle used to queue its own measure-and-resize, and a run of quick clicks
        # on Show the raw numbers left the app answering nothing for a while (user, 2026-12-07: "i kinda froze the app")
        if getattr(self,'_follow_queued',False):return
        self._follow_queued=True;QTimer.singleShot(60,self._follow_motion)

    def _motion_height(self):
        """How tall the window must be for the whole Motion page. The page also gets that as its least height, so a window
        that cannot be that tall scrolls: it used to squeeze the page until rows sat on each other (user, 2026-12-04: "raw bad")."""
        # at the window's own width: sizeHint alone sizes the wrapped lines for a narrow page, which left an empty band
        # under the numbers (user, 2026-12-07: "what this are for")
        self.motion_tab.setMinimumHeight(0);wide=max(self.width(),780);page=self.motion_tab.sizeHint().height()
        if self.motion_tab.layout() is not None and self.motion_tab.layout().hasHeightForWidth():page=self.motion_tab.layout().totalHeightForWidth(wide)
        self.motion_tab.setMinimumHeight(page)
        return page+self.tabs.tabBar().sizeHint().height()+self.close_button.sizeHint().height()+14+12+4

    def _follow_motion(self):
        self._follow_queued=False
        if self.motion_tab is None:return
        tall=self._motion_height();self.size_wanted=(780,tall)
        if self.screen() is None:self.resize(self.width(),tall);return
        area=self.screen().availableGeometry();bar=self.geometry().top()-self.frameGeometry().top()
        tall=min(tall,area.height()-bar-16);top=min(self.geometry().top(),area.bottom()-8-tall)      # no room below: the window moves up before it gives up height
        self.setGeometry(self.geometry().left(),max(area.top()+bar,top),self.width(),max(300,tall))

    def height_needed(self):
        """Tall enough to show everything without a scroll bar (user, 2026-12-04: "cpu has scroll bars"); the screen still caps it."""
        if self.tabs is not None and self.tabs.currentWidget() is not self.body_scroll:return 0   # the Motion tab has its own fixed size
        body=self.body_scroll.widget();lay=body.layout();width=self.size_wanted[0]
        bar=self.tabs.tabBar().sizeHint().height() if self.tabs is not None and self.tabs.count()>1 else 0
        tall=lay.totalHeightForWidth(width) if lay.hasHeightForWidth() else body.sizeHint().height()
        return tall+bar+self.close_button.sizeHint().height()+14+12+10

    def update_mode(self):
        automatic=self.mode.currentData()=='auto'
        recommendation=resources.recommended_limits() if automatic else None
        for slider in self.controls:slider.setEnabled(not automatic)
        if recommendation:
            for key,value in [('memory',recommendation['memory_gb']),('threads',recommendation['cpu_threads']),('gpu',recommendation['gpu_jobs'])]:self.values[key].setValue(round(value))
        self.save.setEnabled(not automatic or recommendation is not None)
        if automatic:
            from app2.builder.backend_notes import cuda_available
            self.note.setText('Auto checks available RAM, the desktop reserve, and CPU count before the next step.' if cuda_available() is False else 'Auto checks available RAM, the desktop reserve, CPU count, and free GPU memory before the next step.')
        else:self.note.setText('Saved limits start with the next build step. Running jobs keep their current limits.')
        if not runner.scopes_available():self.note.setText(self.note.text()+' This PC has no systemd user session, so builds run without the RAM and CPU caps. Close other heavy apps while building.')

    def save_limits(self):
        try:
            resources.save_limits(self.values['memory'].value(),self.values['threads'].value(),self.values['gpu'].value(),self.mode.currentData())
            self.note.setText('Saved for the next build step. Running jobs keep their current limits.')
        except (OSError,ValueError) as error:self.note.setText('Limits were not saved: '+str(error))

    def refresh(self):
        self._fit_gpu_controls()
        if self.sampler is None:return
        sample=self.sampler.last or {};rows=list(getattr(self.sampler,'samples',[]))
        average=getattr(getattr(self.sampler,'build_usage',None),'average',{})
        if self.tile=='SCANNER':self.refresh_scanner();return
        key={'CPU':'cpu','GPU':'gpu','RAM':'ram_used'}[self.tile]
        if self.tile=='RAM':
            total=sample.get('ram_used',0);app=sample.get('app_ram',0)
            self.current.setText('RAM: %.1f of %.1f GiB used'%(gib(total),gib(sample.get('ram_total',0))))
            kind=sample.get('app_ram_kind','memory estimate')
            self.accounting.setText('PointYoink: %.2f GiB%s. Rest of PC: %.2f GiB.'%(gib(app),'' if kind=='PSS' else ' (%s)'%kind,gib(max(0,total-app))))   # PSS is the exact count: no word needed
            values=lambda row:100*row.get('ram_used',0)/max(1,row.get('ram_total',1))
            own=lambda row:100*row.get('app_ram',0)/max(1,row.get('ram_total',1))
        elif self.tile=='CPU':
            total=sample.get('cpu',0);app=sample.get('app_cpu',0)
            self.current.setText('CPU: %.1f%% in use'%total)
            self.accounting.setText('PointYoink: %.1f%%. Rest of PC: %.1f%%.'%(app,max(0,total-app)))
            values=lambda row:row.get('cpu',0);own=lambda row:row.get('app_cpu',0)
        else:
            self.current.setText('GPU: %.1f%%. Video memory: %.1f of %.1f GiB.'%(sample.get('gpu',0),gib(sample.get('vram_used',0)),gib(sample.get('vram_total',0))))
            app=sample.get('app_vram')
            self.accounting.setText(('Video memory per app is unavailable.' if app is None else 'PointYoink video memory: %.2f GiB. Rest of PC: %.2f GiB.'%(gib(app),gib(max(0,sample.get('vram_used',0)-app)))))
            values=lambda row:row.get('gpu',0);own=None
        if key not in sample:
            self.current.setText(self.tile+' information is unavailable.');self.accounting.setText('No current sample was reported.')
        self.graph.series=[([values(row) for row in rows],WHOLE)]
        if own:self.graph.series.append(([own(row) for row in rows],OWN))
        self.graph.update();self.key_own.setVisible(bool(own))
        if average.get('samples',0) and key in average:
            if self.tile=='RAM':text='%.2f GiB used; PointYoink %.2f GiB'%(gib(average.get(key,0)),gib(average.get('app_ram',0)))
            elif self.tile=='CPU':text='whole PC %.1f%%, PointYoink %.1f%%'%(average.get('cpu',0),average.get('app_cpu',0))
            else:text='%.1f%%; app video memory %s'%(average.get(key,0),'unavailable' if average.get('app_vram') is None else '%.2f GiB'%gib(average['app_vram']))
            # the time goes first and the line stays short: ", over 0 s." wrapped onto a line of its own (user 2026-12-09)
            secs=round(average.get('seconds',0));self.average.setText('Last build average (%s): '%('under 1 s' if secs<1 else '%d s'%secs)+text+'.')
        else:self.average.setText('Last build average: no build samples yet.')
        from app2.builder.backend_notes import cuda_available
        if cuda_available() is False:return
        from scanner.stages.parallel import GPU_JOB_BYTES,GPU_RESERVE
        free=max(0,sample.get('vram_total',0)-sample.get('vram_used',0)-GPU_RESERVE)
        slots=max(1,min(2,int(free//GPU_JOB_BYTES))) if sample.get('vram_total') else 1
        if self.mode.currentData()=='auto':self.values['gpu'].setValue(slots)
        self.gpu_note.setText('A GPU job is planned at %.1f GiB of video memory, with %.1f GiB kept free. %d job%s %s now; the Fused step can need more.'%(gib(GPU_JOB_BYTES),gib(GPU_RESERVE),slots,'' if slots==1 else 's','fits' if slots==1 else 'fit'))
        if self.tile=='GPU':
            snapshot=getattr(getattr(self.parentWidget(),'build',None),'snap',None)
            details=fusion_memory_rows(snapshot)
            if details!=getattr(self,'_fusion_rows',None):
                self._fusion_rows=details;self.fusion_table.setRowCount(len(details))
                for row,values in enumerate(details):
                    for column,value in enumerate(values):self.fusion_table.setItem(row,column,QTableWidgetItem(value))
                self._fit_gpu_controls()

    def refresh_scanner(self):
        window=self.parentWidget();session=getattr(window,'session',None);source=getattr(session,'source',None)
        # A stream whose scanner is gone is not a connection: with the RANGE swapped for a MIRACO this window kept saying
        # "RANGE on USB, 0.0 frames per second" while the Scan page said a MIRACO was plugged in (user, 2026-12-07).
        present=getattr(source,'present',None);gone=bool(getattr(source,'running',False)) and callable(present) and not present()
        if source is None or not getattr(source,'running',False) or getattr(source,'kind','')=='replay' or gone:
            from app2.qt import link_status
            transfer = link_status.state.get('wifi') == 'receiving'
            self.current.setText('Scanner connected over Wi-Fi for file transfer' if transfer else 'Scanner not connected')
            self.accounting.setText('Transfer: %.1f MB/s. No live camera frame rate.'%(link_status.state.get('rate',0)/(1<<20)) if transfer else 'No live link, frame rate, or motion data.')
            plugged=None if transfer else plugged_text()      # the tile said USB while this said "not connected" (user, 2026-12-04)
            if plugged:self.current.setText(plugged[0]);self.accounting.setText(plugged[1])
            why=source.gone_text() if gone and callable(getattr(source,'gone_text',None)) else ''
            if plugged and 'Start a new project' in why:self.accounting.setText(why)      # the other scanner: the Scan page has the New scan button
            motion=getattr(getattr(window,'motion_panel',None),'client',None);state=motion.snapshot()[0] if motion is not None and self.motion_tab is not None else None
            words={'Receiving':'Connected over Wi-Fi','Connecting':'Connecting...','Waiting for data':'Connected, waiting for data','Stale':'Connected, nothing new for a while'}
            motion_row=[('Motion',words.get(state,'Looking for the scanner on Wi-Fi...' if getattr(window.motion_panel,'searching',False) else 'Not connected'))] if state is not None else []
            if plugged:self.set_facts([('Scanner',plugged[2]),('Link',plugged[3]),('Camera',plugged[4])]+motion_row)
            elif transfer:self.set_facts([])
            else:      # nothing plugged in: say what to do, and still offer the Scan page (user, 2026-12-04: "this dont have go to scan?")
                self.set_facts([('Scanner','None found'),('To connect','Plug in the scanner\'s USB cable. On a MIRACO, choose PC mode on its screen.')]+motion_row)
            self.open_scan.setVisible((not transfer) and (plugged[5] if plugged else True) and hasattr(window,'show_step'));self.note.setVisible(transfer)
            self.graph.hide();self.legend.hide();self.key_whole.hide();self.key_own.hide();self.average.hide();return
        kind=getattr(source,'kind',type(source).__name__)
        link='Wi-Fi' if 'wifi' in str(kind).lower() else 'USB'
        self.current.setText('Scanner connected over '+link+'\n'+str(getattr(source,'label','')))
        now=time.monotonic();previous=getattr(self,'_frame_sample',None);seq=getattr(source,'seq',0)
        fps=(seq-previous[1])/max(.01,now-previous[0]) if previous else None
        self._frame_sample=(now,seq)
        motion=getattr(getattr(window,'motion_panel',None),'client',None)
        status,sample,count,age=motion.snapshot() if motion is not None else ('Disconnected',None,0,None)
        line='Camera: measuring...' if fps is None else 'Camera: %.1f frames per second'%max(0,fps)
        if getattr(source,'depth_dev',None):line+='\nDepth stream: '+str(source.depth_dev)
        line+='\nMotion: '+status+('; %d packets'%count if sample is not None else '')
        self.set_facts([('Scanner',str(getattr(source,'label','') or 'Scanner')),('Link',link),('Camera','Measuring...' if fps is None else '%.1f frames per second'%max(0,fps))]+([('Motion',{'Receiving':'Connected over Wi-Fi'}.get(status,status)+(', {:,} readings'.format(int(count)) if sample is not None else ''))] if self.motion_tab is not None else []))
        self.open_scan.hide();self.note.hide()
        self.accounting.setText(line);self.graph.floor=6.;self.graph.unit=' fps';self.graph.show();self.legend.show();self.key_whole.hide();self.key_own.hide();self.average.hide()
        self._rates=getattr(self,'_rates',[])+([max(0,fps)] if fps is not None else [])
        self._rates=self._rates[-120:];self.graph.series=[(self._rates,WHOLE)];self.graph.update();self.legend.setText('Camera frames per second over the last two minutes. %s a drop to 0 means the scanner stopped sending pictures.'%('About 10 is normal;' if getattr(source,'model',None)=='range' else 'About 8 is normal;'))

    def show_tab(self,name):
        if self.tabs is None:return
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i)==name:self.tabs.setCurrentIndex(i)

    def closeEvent(self,event):
        self.timer.stop()
        if self.motion_tab is not None and hasattr(self.motion_tab,'raw_toggle'):
            try:self.motion_tab.raw_toggle.toggled.disconnect(self.motion_resized)
            except (RuntimeError,TypeError):pass
            try:self.motion_tab.record_button.toggled.disconnect(self.motion_resized)
            except (RuntimeError,TypeError,AttributeError):pass
        if self.motion_tab is not None and self.parentWidget() is not None:   # the window keeps the motion page for the next time
            # takeWidget first: the scroll area owns the page and watches its events. Taken away with setParent alone, the
            # closed window's scroll area kept both, and went on laying out (and, once collected, deleted) a page the main
            # window was still using. That crashed the app in Qt's text layout: core dumps of 2026-12-04 (twice, seen as
            # "froze" with the Scanner window open) and 2026-12-07 01:58, all in QScrollArea::eventFilter > QLabel::heightForWidth.
            if self.motion_scroll is not None and self.motion_scroll.widget() is self.motion_tab:self.motion_scroll.takeWidget()
            self.motion_scroll=None
            self.motion_tab.setMinimumHeight(0);self.motion_tab.setParent(self.parentWidget());self.motion_tab.hide();self.motion_tab=None
        super().closeEvent(event)


def plugged_text():
    """(headline, what to do) for a scanner that is on USB while nothing is streaming from it, or None when none is plugged in."""
    from app2.scan.usb_mode import usb_mode,scanner_model,unsupported_name
    mode=usb_mode()
    if not mode:return None
    other=unsupported_name() if mode=='other' else ''
    if other:return (other+' plugged in over USB',"PointYoink can't scan with it yet. Help > Test a scanner makes a report that helps to add it.",other,'USB','Off. Not supported yet.',False)
    name={'range':'RANGE','miraco':'MIRACO'}.get(scanner_model(),'Scanner')
    # headline, what to do, then the Status card's Scanner / Link / Camera values, and whether the Scan page can use it now
    if mode=='pc':return (name+' plugged in over USB'+('' if name=='RANGE' else ', in PC mode'),'Ready to scan. The camera frame rate shows here while the Scan page is open.',name,'USB' if name=='RANGE' else 'USB, PC mode','Off until the Scan page is open',True)
    if mode=='transfer':return (name+' plugged in over USB, in File Transfer mode','Ready to import scans. To scan live, choose PC mode on the scanner.',name,'USB, File Transfer mode','Off. Choose PC mode on the scanner to scan live.',False)
    return (name+' plugged in over USB, in another mode','Choose PC mode on the scanner to scan live, or File Transfer to import scans.',name,'USB, another mode','Off. Choose PC mode on the scanner to scan live.',False)


def fusion_memory_rows(snapshot):
    """Latest per-job plans and measured process peaks from recorded fusion node statistics."""
    if snapshot is None: return []
    sides = {side['id']: side.get('n') for side in getattr(snapshot, 'sides', []) or []}
    rows = []
    for group in getattr(snapshot, 'groups', []) or []:
        for node in group.get('nodes', []):
            identity = node.get('id', '')
            if identity != 'fused' and not identity.startswith('side.fuse@'): continue
            stats = node.get('stats') or {}
            planned, peak = stats.get('estimated_peak_bytes'), stats.get('peak_vram_bytes')
            if planned is None and peak is None: continue
            name = 'Fused' if identity == 'fused' else 'Side %s' % (sides.get(identity.split('@', 1)[1]) or node.get('n') or '')
            rows.append([name.strip(), 'Not recorded' if planned is None else '%.2f GiB' % gib(planned), 'Not recorded' if peak is None else '%.2f GiB' % gib(peak)])
    return rows
