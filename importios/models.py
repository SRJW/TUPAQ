"""Virtual song rows with stable selection while sorting by values, not labels."""
from collections import OrderedDict
from .i18n import tr, Text, render
import unicodedata
import math

from PySide6.QtCore import QAbstractTableModel,Qt,Signal
from PySide6.QtWidgets import QTableWidgetItem,QStyledItemDelegate,QStyleOptionViewItem,QStyle,QApplication
from PySide6.QtGui import QColor,QPainter,QPen,QPalette,QPainterPath

SORT_ROLE = int(Qt.ItemDataRole.UserRole)+1
LYRICS_ROLE = SORT_ROLE+1
HEADERS = ['Canción','Artista','Álbum','Formato','Duración','Tamaño']


def duration_label(value):
    if not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:return '—'
    seconds=max(1,round(value));return f'{seconds//60}:{seconds%60:02}'


def text_key(value):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(value)).casefold() if not unicodedata.combining(c))


def byte_label(size):
    if not isinstance(size,int) or size < 0:return '—'
    if size < 1024:return f'{size} B'
    if size < 1024**2:return f'{size/1024:.1f} KB'
    if size < 1024**3:return f'{size/1024**2:.1f} MB'
    return f'{size/1024**3:.2f} GB'


class SortableItem(QTableWidgetItem):
    def __init__(self, value):
        self._message=value if isinstance(value,Text) else None
        super().__init__(str(value))

    def setText(self,value):
        self._message=value if isinstance(value,Text) else None
        super().setText(str(value))

    def retranslate(self):
        if self._message is not None:super().setText(render(self._message.source))

    def __lt__(self, other):
        left,right = self.data(SORT_ROLE),other.data(SORT_ROLE)
        if isinstance(left,(int,float)) and isinstance(right,(int,float)):
            return left < right
        if isinstance(left,str) and isinstance(right,str):
            return left < right
        return text_key(self.text()) < text_key(other.text())


class SelectionDelegate(QStyledItemDelegate):
    """Keep native checkbox interaction with a legible indicator in both themes."""
    def paint(self,painter,option,index):
        option=QStyleOptionViewItem(option);self.initStyleOption(option,index)
        super().paint(painter,option,index)
        if index.column()==0 and index.data(LYRICS_ROLE):
            style=option.widget.style() if option.widget else QApplication.style()
            icon=style.subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration,option,option.widget)
            from PySide6.QtCore import QRectF
            rect=QRectF(icon.right()-14,icon.bottom()-13,16,14)
            painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(option.palette.color(QPalette.ColorRole.Base),1));painter.setBrush(option.palette.color(QPalette.ColorRole.Text));painter.drawRoundedRect(rect,3,3)
            painter.setPen(QPen(option.palette.color(QPalette.ColorRole.Base),1))
            for y in (4,7,10):painter.drawLine(int(rect.x()+4),int(rect.y()+y),int(rect.x()+12),int(rect.y()+y))
            painter.restore()
        if not option.features & QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator:return
        style=option.widget.style() if option.widget else QApplication.style()
        raw_rect=style.subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator,option,option.widget)
        if not raw_rect.isValid():return
        from PySide6.QtCore import QRectF
        side=min(raw_rect.width(),raw_rect.height(),16)
        cx,cy=raw_rect.center().x()+.5,raw_rect.center().y()+.5
        rect=QRectF(cx-side/2,cy-side/2,side,side).adjusted(.75,.75,-.75,-.75)
        dark=bool(option.widget and option.widget.property('darkTheme'))
        apple_music=bool(option.widget and option.widget.property('appleMusic'))
        liquid_glass=bool(option.widget and option.widget.property('liquidGlass'))
        hovered=bool(option.state & QStyle.StateFlag.State_MouseOver)
        accent=QColor(option.widget.property('checkAccent')) if option.widget and option.widget.property('checkAccent') else option.palette.color(QPalette.ColorRole.Highlight)
        fg=QColor(option.widget.property('checkForeground')) if option.widget and option.widget.property('checkForeground') else option.palette.color(QPalette.ColorRole.Text)
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.checkState==Qt.CheckState.Unchecked:
            if liquid_glass:
                border=QColor(255,255,255,155 if hovered else 92) if dark else QColor(20,25,40,130 if hovered else 76)
                fill=QColor(255,255,255,26 if hovered else 14) if dark else QColor(255,255,255,190 if hovered else 145)
            elif apple_music:
                border=QColor('#8e8e93' if hovered else '#545458') if dark else QColor('#8e8e93' if hovered else '#c7c7cc')
                fill=QColor(255,255,255,14 if hovered else 6) if dark else QColor(0,0,0,10 if hovered else 4)
            else:
                border=QColor('#789b9d' if hovered else '#4e6f72') if dark else QColor('#6d898b' if hovered else '#b4c3c2')
                fill=QColor(255,255,255,14 if hovered else 6) if dark else QColor(19,49,51,12 if hovered else 4)
            painter.setPen(QPen(border,1.25))
            painter.setBrush(fill)
            painter.drawRoundedRect(rect,4.5,4.5)
        else:
            painter.setPen(QPen(accent,1.25))
            painter.setBrush(accent)
            painter.drawRoundedRect(rect,4.5,4.5)
            painter.setPen(QPen(fg,1.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            x,y,w,h=rect.x(),rect.y(),rect.width(),rect.height()
            if option.checkState==Qt.CheckState.Checked:
                path=QPainterPath();path.moveTo(x+w*.23,y+h*.52);path.lineTo(x+w*.43,y+h*.72);path.lineTo(x+w*.79,y+h*.30);painter.drawPath(path)
            elif option.checkState==Qt.CheckState.PartiallyChecked:
                painter.drawLine(QRectF(x+w*.25,y+h*.5,w*.5,0).topLeft(),QRectF(x+w*.25,y+h*.5,w*.5,0).topRight())
        painter.restore()


class FormatBadgeDelegate(QStyledItemDelegate):
    """Render audio format labels as subtle, theme-coherent pills."""
    def paint(self,painter,option,index):
        option=QStyleOptionViewItem(option);self.initStyleOption(option,index)
        text=(option.text or '').strip()
        option.text=''
        style=option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem,option,painter,option.widget)
        if not text:return
        dark=bool(option.widget and option.widget.property('darkTheme'))
        apple_music=bool(option.widget and option.widget.property('appleMusic'))
        liquid_glass=bool(option.widget and option.widget.property('liquidGlass'))
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if text=='—':
            painter.setPen(option.palette.color(QPalette.ColorRole.Mid))
            painter.drawText(option.rect,Qt.AlignmentFlag.AlignCenter,text)
            painter.restore();return
        upper=text.upper()
        selected=bool(option.state & QStyle.StateFlag.State_Selected)
        if liquid_glass:
            if selected:
                bg,border,fg=QColor(255,255,255,46),QColor(255,255,255,145),QColor('#ffffff')
            elif 'ALAC' in upper:
                bg,border,fg=(QColor(154,108,255,72),QColor(216,192,255,125),QColor('#f0e5ff')) if dark else (QColor(104,76,228,36),QColor(104,76,228,88),QColor('#4732b3'))
            elif 'WAV' in upper or 'AIFF' in upper:
                bg,border,fg=(QColor(72,216,184,56),QColor(148,242,220,104),QColor('#caf9ee')) if dark else (QColor(22,158,124,36),QColor(22,158,124,84),QColor('#116650'))
            elif 'M4P' in upper or 'PROTEGIDO' in upper:
                bg,border,fg=(QColor(255,108,124,62),QColor(255,168,178,108),QColor('#ffd9de')) if dark else (QColor(208,52,72,36),QColor(208,52,72,84),QColor('#991f30'))
            else:
                bg,border,fg=(QColor(255,255,255,36),QColor(255,255,255,72),QColor('#f4f6fb')) if dark else (QColor(255,255,255,174),QColor(165,180,205,165),QColor('#2c364d'))
        elif apple_music:
            if 'ALAC' in upper:
                bg,border,fg=('#3a1922','#7d293b','#ff7a8d') if dark else ('#fff0f2','#f7b7c1','#d70022')
            elif 'WAV' in upper or 'AIFF' in upper:
                bg,border,fg=('#2c2c2e','#48484a','#e5e5ea') if dark else ('#f2f2f7','#d1d1d6','#3a3a3c')
            elif 'M4P' in upper or 'PROTEGIDO' in upper:
                bg,border,fg=('#3d2224','#753c40','#ff9f9f') if dark else ('#fae9ea','#e5bec1','#8f2d34')
            else:
                bg,border,fg=('#262629','#3a3a3c','#c7c7cc') if dark else ('#f5f5f7','#dcdce0','#48484a')
        elif 'ALAC' in upper:
            bg,border,fg=('#3d2c1e','#785231','#ffbe85') if dark else ('#fdf0e4','#eac8a8','#9a4200')
        elif 'WAV' in upper or 'AIFF' in upper:
            bg,border,fg=('#183b36','#2e6b62','#8ce0c5') if dark else ('#e6f4ee','#b7decf','#175f49')
        elif 'M4P' in upper or 'PROTEGIDO' in upper:
            bg,border,fg=('#3d2728','#75474a','#f2a3a7') if dark else ('#fae9ea','#e5bec1','#8f2d34')
        elif 'MP3' in upper:
            bg,border,fg=('#1d3a44','#345d6b','#b7dce8') if dark else ('#e8f1f5','#c2d8e1','#1f5266')
        else:
            bg,border,fg=('#1b3c3f','#326166','#b2e2e0') if dark else ('#e4f1f0','#bcd9d7','#19595c')
        font=option.font;font.setPointSizeF(max(8.0,font.pointSizeF()-.7));font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        metrics=painter.fontMetrics()
        pill_w=min(option.rect.width()-10,metrics.horizontalAdvance(text)+18)
        pill_h=min(option.rect.height()-10,max(22,metrics.height()+6))
        from PySide6.QtCore import QRectF
        rect=QRectF(option.rect.x()+(option.rect.width()-pill_w)/2,option.rect.y()+(option.rect.height()-pill_h)/2,pill_w,pill_h)
        painter.setPen(QPen(QColor(border),1))
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(rect,8 if liquid_glass else 6,8 if liquid_glass else 6)
        painter.setPen(QColor(fg))
        painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,metrics.elidedText(text,Qt.TextElideMode.ElideRight,int(pill_w-10)))
        painter.restore()


class StatusBadgeDelegate(QStyledItemDelegate):
    """Render import queue status cells as subtle, theme-coherent pills."""
    def paint(self,painter,option,index):
        option=QStyleOptionViewItem(option);self.initStyleOption(option,index)
        text=(option.text or '').strip()
        option.text=''
        style=option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem,option,painter,option.widget)
        if not text:return
        dark=bool(option.widget and option.widget.property('darkTheme'))
        apple_music=bool(option.widget and option.widget.property('appleMusic'))
        liquid_glass=bool(option.widget and option.widget.property('liquidGlass'))
        selected=bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lower=text.casefold()
        if liquid_glass and selected:
            bg,border,fg=QColor(255,255,255,46),QColor(255,255,255,145),QColor('#ffffff')
        elif 'iphone' in lower or 'already' in lower:
            if liquid_glass:
                bg,border,fg=(QColor(154,108,255,72),QColor(216,192,255,125),QColor('#f0e5ff')) if dark else (QColor(104,76,228,36),QColor(104,76,228,88),QColor('#4732b3'))
            elif apple_music:
                bg,border,fg=('#3a1922','#7d293b','#ff7a8d') if dark else ('#fff0f2','#f7b7c1','#d70022')
            else:
                bg,border,fg=('#3d2c1e','#785231','#ffbe85') if dark else ('#fdf0e4','#eac8a8','#9a4200')
        elif 'convert' in lower or 'enviada' in lower or 'sent' in lower:
            bg,border,fg=(QColor(72,216,184,62),QColor(148,242,220,108),QColor('#caf9ee')) if (liquid_glass and dark) else (QColor(22,158,124,36),QColor(22,158,124,84),QColor('#116650')) if liquid_glass else (('#183b36','#2e6b62','#8ce0c5') if dark else ('#e6f4ee','#b7decf','#175f49'))
        elif 'enviando' in lower or 'sending' in lower:
            if liquid_glass:
                bg,border,fg=(QColor(120,170,255,72),QColor(180,210,255,118),QColor('#e8f0ff')) if dark else (QColor(58,118,240,36),QColor(58,118,240,88),QColor('#1e4ec2'))
            elif apple_music:
                bg,border,fg=('#3a1922','#8f2d42','#ff8fa0') if dark else ('#fff0f2','#f7b7c1','#d70022')
            else:
                bg,border,fg=('#3a2a1a','#8a5724','#ffc48c') if dark else ('#fff1e6','#f0c49b','#b34a00')
        else:
            if liquid_glass:
                bg,border,fg=(QColor(255,255,255,36),QColor(255,255,255,72),QColor('#f4f6fb')) if dark else (QColor(255,255,255,174),QColor(165,180,205,165),QColor('#2c364d'))
            elif apple_music:
                bg,border,fg=('#262629','#3a3a3c','#c7c7cc') if dark else ('#f5f5f7','#dcdce0','#48484a')
            else:
                bg,border,fg=('#1b3639','#2d5054','#b8cfce') if dark else ('#eef3f2','#d4e0de','#395759')
        font=option.font;font.setPointSizeF(max(8.0,font.pointSizeF()-.7));font.setWeight(font.Weight.Medium)
        painter.setFont(font)
        metrics=painter.fontMetrics()
        pill_w=min(option.rect.width()-10,metrics.horizontalAdvance(text)+18)
        pill_h=min(option.rect.height()-10,max(22,metrics.height()+6))
        from PySide6.QtCore import QRectF
        rect=QRectF(option.rect.x()+4,option.rect.y()+(option.rect.height()-pill_h)/2,pill_w,pill_h)
        painter.setPen(QPen(QColor(border),1))
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(rect,8 if liquid_glass else 6,8 if liquid_glass else 6)
        painter.setPen(QColor(fg))
        painter.drawText(rect,Qt.AlignmentFlag.AlignCenter,metrics.elidedText(text,Qt.TextElideMode.ElideRight,int(pill_w-10)))
        painter.restore()


class LibraryModel(QAbstractTableModel):
    checkedChanged=Signal()
    def __init__(self,parent=None):
        super().__init__(parent)
        self.tracks=[];self.icons=OrderedDict();self.default_icon=None
        self.secondary_color=None
        self.sort_column=0;self.sort_order=Qt.SortOrder.AscendingOrder
        self.rows={};self.checked=set();self.icon_keys={}

    @staticmethod
    def cover_key(track):
        return (track.get('afc_path'),tuple(track.get('artwork_paths') or []),track.get('album'),track.get('title'))

    def replace(self,tracks,preserve_icons=False):
        if not preserve_icons:self.icons.clear();self.icon_keys.clear()
        else:
            for track in tracks:
                identifier=track.get('id')
                if identifier in self.icons and self.icon_keys.get(identifier)!=self.cover_key(track):
                    self.icons.pop(identifier,None);self.icon_keys.pop(identifier,None)
        self.beginResetModel();self.tracks=tracks;self.endResetModel()
        self.sort(self.sort_column,self.sort_order)

    def sort(self,column,order=Qt.SortOrder.AscendingOrder):
        if not 0 <= column < len(HEADERS):return
        self.sort_column,self.sort_order=column,order
        self.layoutAboutToBeChanged.emit()
        persistent=self.persistentIndexList()
        old=[(id(self.tracks[index.row()]),index.column()) for index in persistent]
        def value(track):
            if column in (0,1,2):return text_key(track.get(('title','artist','album')[column],''))
            if column == 3:return text_key(track.get('format_label') or '')
            if column == 4:
                value=track.get('duration')
                return value if isinstance(value,(int,float)) and value>0 else (float('inf') if order==Qt.SortOrder.AscendingOrder else float('-inf'))
            if column == 5:
                size=track.get('size')
                return size if type(size) is int else (float('inf') if order==Qt.SortOrder.AscendingOrder else float('-inf'))
            return text_key('Protegido' if str(track.get('afc_path','')).endswith('.m4p') else
                            'Disponible' if track.get('afc_path') else 'No accesible')
        self.tracks.sort(key=value,reverse=order==Qt.SortOrder.DescendingOrder)
        positions={id(track):row for row,track in enumerate(self.tracks)}
        self.rows={track.get('id'):row for row,track in enumerate(self.tracks)}
        self.changePersistentIndexList(persistent,[self.index(positions[token],col) for token,col in old])
        self.layoutChanged.emit()

    def flags(self,index):
        flags=super().flags(index)
        return flags|Qt.ItemFlag.ItemIsUserCheckable if index.isValid() and index.column()==0 else flags

    def setData(self,index,value,role=Qt.ItemDataRole.EditRole):
        if role!=Qt.ItemDataRole.CheckStateRole or not index.isValid() or index.column()!=0:return False
        identifier=self.tracks[index.row()]['id']
        if value in (Qt.CheckState.Checked,Qt.CheckState.Checked.value):self.checked.add(identifier)
        else:self.checked.discard(identifier)
        self.dataChanged.emit(index,index,[Qt.ItemDataRole.CheckStateRole]);self.checkedChanged.emit();return True

    def check_visible(self,checked):
        ids={track['id'] for track in self.tracks}
        if checked:self.checked.update(ids)
        else:self.checked.difference_update(ids)
        if self.tracks:self.dataChanged.emit(self.index(0,0),self.index(len(self.tracks)-1,0),[Qt.ItemDataRole.CheckStateRole])
        self.checkedChanged.emit()

    def set_icon(self,identifier,icon):
        row=self.rows.get(identifier)
        if row is not None:self.icon_keys[identifier]=self.cover_key(self.tracks[row])
        self.icons[identifier]=icon;self.icons.move_to_end(identifier)
        while len(self.icons)>96:
            old,_=self.icons.popitem(last=False);self.icon_keys.pop(old,None);self._changed(old,0,0)
        self._changed(identifier,0,0)

    def set_details(self,identifier,details):
        row=self.rows.get(identifier)
        if row is None:return
        self.tracks[row].update(details)
        self._changed(identifier,0,5)
        if self.sort_column in (3,4,5):self.sort(self.sort_column,self.sort_order)

    def _changed(self,identifier,first,last):
        row=self.rows.get(identifier)
        if row is not None:self.dataChanged.emit(self.index(row,first),self.index(row,last))

    def rowCount(self,parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.tracks)

    def columnCount(self,parent=None):
        return 0 if parent is not None and parent.isValid() else len(HEADERS)

    def headerData(self,section,orientation,role=Qt.ItemDataRole.DisplayRole):
        if orientation==Qt.Orientation.Horizontal and 0<=section<len(HEADERS):
            if role==Qt.ItemDataRole.DisplayRole:return str(tr(HEADERS[section]))
            if role==Qt.ItemDataRole.TextAlignmentRole:
                if section==3:return int(Qt.AlignmentFlag.AlignCenter)
                if section in (4,5):return int(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                return int(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter)

    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0<=index.row()<len(self.tracks):return None
        track=self.tracks[index.row()];column=index.column()
        if role==Qt.ItemDataRole.FontRole and column==0:
            from PySide6.QtGui import QFont
            font=QApplication.font();font.setWeight(QFont.Weight.Medium);return font
        if role==Qt.ItemDataRole.ForegroundRole and column in (1,2) and self.secondary_color is not None:
            return self.secondary_color
        if role==Qt.ItemDataRole.TextAlignmentRole:
            if column==3:return int(Qt.AlignmentFlag.AlignCenter)
            if column in (4,5):return int(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter)
        if column==0 and role==LYRICS_ROLE:
            from .lyrics import state
            return state(track)
        if column==0 and role==Qt.ItemDataRole.CheckStateRole:return Qt.CheckState.Checked if track['id'] in self.checked else Qt.CheckState.Unchecked
        if column==0 and role==Qt.ItemDataRole.DecorationRole:return self.icons.get(track.get('id'),self.default_icon)
        if role==Qt.ItemDataRole.ToolTipRole and column<3:
            from .lyrics import label
            return track['title']+'\n'+label(track) if column==0 else track[('title','artist','album')[column]]
        if role==Qt.ItemDataRole.ToolTipRole and column in (3,5):
            origin=track.get('format_source' if column==3 else 'size_source')
            return 'Comprobado por USB' if origin in ('header','usb') else 'Dato del catálogo; se comprobará al mostrar la fila' if origin else 'No hay información suficiente para determinarlo'
        if role!=Qt.ItemDataRole.DisplayRole:return None
        if column<3:return track[('title','artist','album')[column]]
        if column==3:return track.get('format_label') or '—'
        if column==4:return duration_label(track.get('duration'))
        if column==5:return byte_label(track.get('size'))
        path=track.get('afc_path')
        return 'Original protegido' if path and path.lower().endswith('.m4p') else 'Disponible' if path else 'Sin acceso USB'
