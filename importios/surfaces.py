"""Cached atmospheric backdrop for translucent native panels."""
from PySide6.QtCore import Qt,QPointF
from PySide6.QtGui import QColor,QPainter,QPixmap,QImage,QLinearGradient,QRadialGradient
from PySide6.QtWidgets import QWidget

class Atmosphere(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.dark=True;self.mood=3;self.native_glass=False;self.cache=None;self.artwork=None;self.artwork_key=None;self.setObjectName('shell')
    def set_scene(self,dark,mood,native_glass=False):
        if (self.dark,self.mood,self.native_glass)!=(dark,mood,native_glass):
            self.dark,self.mood,self.native_glass=dark,mood,bool(native_glass);self.cache=None;self.update()
    def set_artwork(self,image=None,key=None):
        if image is None or (hasattr(image,'isNull') and image.isNull()):
            if self.artwork is not None or self.artwork_key is not None:
                self.artwork=None;self.artwork_key=None;self.cache=None;self.update()
            return
        if key is not None and key==self.artwork_key and self.artwork is not None:
            return
        if isinstance(image,QPixmap):image=image.toImage()
        if not isinstance(image,QImage) or image.isNull():return
        self.artwork=image.scaled(24,24,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
        self.artwork_key=key;self.cache=None;self.update()
    def paintEvent(self,event):
        size=self.size()
        if self.cache is None or self.cache.size()!=size:
            self.cache=QPixmap(size)
            self.cache.fill(Qt.GlobalColor.transparent)
            p=QPainter(self.cache);p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            reduced=getattr(self,'reduced',False)
            if self.mood==5 and self.native_glass:
                # Native OS compositor (macOS NSGlassEffectView / Win11 Desktop Acrylic) provides real blur.
                # Keep Qt surface clear with an ultra-sheer tint and optional faint artwork color bloom.
                if not reduced and self.artwork is not None and not self.artwork.isNull():
                    blurred=self.artwork.scaled(size,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
                    bx=max(0,(blurred.width()-size.width())//2);by=max(0,(blurred.height()-size.height())//2)
                    p.save();p.setOpacity(.20 if self.dark else .12)
                    p.drawImage(0,0,blurred,bx,by,size.width(),size.height())
                    p.restore()
                veil=QColor(18,20,26,56 if reduced else 26) if self.dark else QColor(246,249,255,90 if reduced else 34)
                p.fillRect(self.rect(),veil)
                p.end()
            else:
                if self.dark:
                    sets=[('#172c40','#091420','#18394d','#28526a','#132838'),
                          ('#123b64','#17132c','#245bd5','#116964','#5c2789'),
                          ('#7d260f','#281321','#e45e11','#9a2325','#5c183e'),
                          ('#0f2527','#0d1b1e','#304c49','#113b3d','#21332f'),
                          ('#17171a','#101012','#3d1822','#242429','#1b1b1f'),
                          ('#2b241d','#141722','#a88342','#78385c','#355894')]
                else:sets=[('#edf5fb','#e9ecf5','#97bedc','#b0c6e2','#c9d2e8'),
                           ('#e3f1ff','#f0eafb','#93c7ff','#8fd7d0','#c7a6ec'),
                           ('#fff0de','#f9e2ec','#ffbc77','#efa0a1','#e8b2d0'),
                           ('#fffdfb','#f8f4ee','#f1d9c5','#e3eeeb','#f3e8da'),
                           ('#ffffff','#f5f5f7','#ffe5e9','#ececf0','#f5f5f7'),
                           ('#e8f1fc','#eef1f8','#88c0ff','#c7b0f8','#8ce0d5')]
                top,bottom,a,b,c=sets[self.mood%len(sets)]
                gradient=QLinearGradient(0,0,size.width(),size.height());gradient.setColorAt(0,QColor(top));gradient.setColorAt(1,QColor(bottom));p.fillRect(self.rect(),gradient)
                if not reduced:
                    if self.mood%len(sets)==5 and self.artwork is not None and not self.artwork.isNull():
                        blurred=self.artwork.scaled(size,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
                        bx=max(0,(blurred.width()-size.width())//2);by=max(0,(blurred.height()-size.height())//2)
                        p.save();p.setOpacity(.58 if self.dark else .26)
                        p.drawImage(0,0,blurred,bx,by,size.width(),size.height())
                        p.restore()
                        veil=QColor(14,15,20,70) if self.dark else QColor(255,255,255,148)
                        p.fillRect(self.rect(),veil)
                    glows=[(.04,.08,.78,a),(.94,.18,.65,b)]
                    if self.mood%len(sets)==5:glows.append((.48,.82,.72,c))
                    for x,y,r,color in glows:
                        glow=QRadialGradient(QPointF(size.width()*x,size.height()*y),max(1,size.width())*r)
                        center=QColor(color);center.setAlpha((88 if self.mood%len(sets)==5 else 48) if self.dark else (60 if self.mood%len(sets)==5 else 38));edge=QColor(color);edge.setAlpha(0)
                        glow.setColorAt(0,center);glow.setColorAt(1,edge);p.fillRect(self.rect(),glow)
                sheen=QLinearGradient(0,0,0,size.height());sheen.setColorAt(0,QColor(255,255,255,(20 if self.mood%len(sets)==5 else 10) if self.dark else (30 if self.mood%len(sets)==5 else 16)));sheen.setColorAt(.32,QColor(255,255,255,0));p.fillRect(self.rect(),sheen);p.end()
        painter=QPainter(self);painter.drawPixmap(0,0,self.cache)

