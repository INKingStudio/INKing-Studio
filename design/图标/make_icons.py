"""INKing Studio 图标的矢量源。改参数后重跑，软件里用到的图标和这个文件夹里的成品会一起更新。

运行：python design/图标/make_icons.py      （需要 pip install resvg-py pillow，打包和运行软件都用不到）

写出：
  app/app.ico             程序、安装器和快捷方式的图标
  app/web/favicon.ico     软件窗口和任务栏的图标（窗口由浏览器打开，显示的是网页图标）
  app/web/ink-mark.svg    界面里的标志，不带底板
改完要把三个文件的 SHA-256 填进 tests/audit_package.py 的 ASSETS，运行时会打印出来。

坐标系 512×512，只用直线和小圆角，由两个数推出来：
  S  正三角形的边长。冠顶中间的空三角和播放三角是同一个三角形，转了 90°。
  G  缝宽。所有切口一样宽，右片段上下两个收头的端面也是这个高度。
左片段的上沿和播放三角一样宽，它的右端对齐空三角的左角。
"""
import hashlib
import io
import math
import pathlib
import struct

K = math.sqrt(3)
RED, CREAM, INK = "#ba3529", "#fff5df", "#151514"
SMALL_RED = "#d23f30"          # 小图标里的播放三角略提亮


# ---- 小工具 ------------------------------------------------------------
def n(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def pt(p):
    return f"{n(p[0])} {n(p[1])}"


def toward(a, b, d):
    k = d / math.hypot(b[0] - a[0], b[1] - a[1])
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


def shape(points, r):
    """多边形，每个角倒半径 r 的圆角。"""
    o = []
    for i, p in enumerate(points):
        a, b = points[i - 1], points[(i + 1) % len(points)]
        u, v = (a[0] - p[0], a[1] - p[1]), (b[0] - p[0], b[1] - p[1])
        d = r / math.tan(math.acos((u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v))) / 2)
        sweep = 1 if u[1] * v[0] - u[0] * v[1] > 0 else 0
        o.append(f"{'L' if o else 'M'}{pt(toward(p, a, d))}A{n(r)} {n(r)} 0 0 {sweep} {pt(toward(p, b, d))}")
    return "".join(o) + "Z"


def fill(d, color, extra=""):
    return f'<path fill="{color}"{extra} d="{d}"/>'


def doc(body, view="0 0 512 512", defs=""):
    """整个文件不带换行：仓库检出时会把换行统一成 CRLF，那样指纹就变了。"""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{defs}{body}</svg>'


# ---- 底板：曲率连续的圆角 -----------------------------------------------
CORNER = [(1.528665, 0), (1.088493, 0), (.868407, 0), (.669934, .065496), (.631494, .074911), (.372824, .169059),
          (.169060, .372824), (.074911, .631494), (0, .868407), (0, 1.088493), (0, 1.528665)]


def tile(s=512, r=115):
    def go(p):
        return f"C{pt(p[1])} {pt(p[2])} {pt(p[3])}L{pt(p[4])}C{pt(p[5])} {pt(p[6])} {pt(p[7])}C{pt(p[8])} {pt(p[9])} {pt(p[10])}"

    def back(p):
        p = p[::-1]
        return f"C{pt(p[1])} {pt(p[2])} {pt(p[3])}C{pt(p[4])} {pt(p[5])} {pt(p[6])}L{pt(p[7])}C{pt(p[8])} {pt(p[9])} {pt(p[10])}"
    tr = [(s - x * r, y * r) for x, y in CORNER]
    br = [(s - x * r, s - y * r) for x, y in CORNER]
    bl = [(x * r, s - y * r) for x, y in CORNER]
    tl = [(x * r, y * r) for x, y in CORNER]
    return f"M{pt(tl[0])}L{pt(tr[0])}{go(tr)}L{pt(br[10])}{back(br)}L{pt(bl[0])}{go(bl)}L{pt(tl[10])}{back(tl)}Z"


# ---- 皇冠 ---------------------------------------------------------------
class Mark:
    """tip 冠尖；base 底边；th 冠顶厚度；g 缝宽；sx 侧峰到中线；vx 谷到中线；flare 两侧外张的角度。
    yb 和 left 平时由上面几个数推出来，小尺寸要对齐像素时才直接给。"""

    def __init__(s, tip=77.2, base=426.8, th=37.6, g=15, sx=209, vx=84.6, flare=8, r=3.8, yb=None, left=None):
        s.cx, s.tip, s.base, s.g, s.sx, s.vx, s.flare, s.r = 256, tip, base, g, sx, vx, flare, r
        s.S = base - yb - g if yb else (base - tip - 2 * th - g) / (1 + K / 2)
        s.y0 = base - s.S                                   # 下排上沿
        s.yb = s.y0 - g                                     # 冠顶下沿
        s.apex = s.yb - s.S * K / 2                         # 空三角的尖
        s.vy = tip + vx * K                                 # 谷
        s.sy = s.vy - (sx - vx) / K                         # 侧峰
        s.x = s.cx - s.S / 2 if left is None else left      # 左片段的右端

    def side(s, y):
        return s.sx - (y - s.sy) * math.tan(math.radians(s.flare))

    def crown(s):
        c, h = s.cx, s.S / 2
        half = [(s.sx, s.sy), (s.side(s.yb), s.yb), (h, s.yb)]
        right, left = [(c + x, y) for x, y in half], [(c - x, y) for x, y in reversed(half)]
        return shape([(c, s.tip), (c + s.vx, s.vy), *right, (c, s.apex), *left, (c - s.vx, s.vy)], s.r)

    def clips(s):
        c, g = s.cx, s.g
        x = s.x + 3 * g                                     # 缺口两条斜边延长到上下沿的位置
        end = x + g * K                                     # 在端面高度等于缝宽的地方收头
        return (shape([(c - s.side(s.y0), s.y0), (s.x, s.y0), (s.x, s.base), (c - s.side(s.base), s.base)], s.r)
                + shape([(end, s.y0), (c + s.side(s.y0), s.y0), (c + s.side(s.base), s.base), (end, s.base), (end, s.base - g),
                         (x + s.S * K / 2, s.y0 + s.S / 2), (end, s.y0 + g)], s.r))

    def play(s):
        x = s.x + s.g
        return shape([(x, s.y0), (x + s.S * K / 2, s.y0 + s.S / 2), (x, s.base)], s.r)

    def body(s):
        return s.crown() + s.clips()


# ---- 成图 ----------------------------------------------------------------
def flat(m=None, red=RED):
    m = m or Mark()
    return doc(fill(tile(), INK) + fill(m.body(), CREAM) + fill(m.play(), red))


def lit(m=None):
    """大图用：很浅的渐变，冠身一道软影，底板上沿一丝高光。"""
    m = m or Mark()
    base = tile()

    def grad(i, a, z, y1, y2):
        return (f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="0" y1="{n(y1)}" x2="0" y2="{n(y2)}">'
                f'<stop offset="0" {a}/><stop offset="1" {z}/></linearGradient>')

    def c(x, o=None):
        return f'stop-color="{x}"' + ("" if o is None else f' stop-opacity="{o}"')
    defs = ("<defs>" + grad("t", c("#2c2a27"), c("#121211"), 0, 512) + grad("c", c("#fffaf0"), c("#f5e8ce"), m.tip, m.base)
            + grad("p", c("#dc4b3b"), c("#b03025"), m.y0, m.base) + grad("e", c("#fff", .11), c("#fff", 0), 0, 150)
            + '<filter id="s" x="-15%" y="-15%" width="130%" height="130%"><feGaussianBlur stdDeviation="9"/></filter>'
            + f'<clipPath id="k"><path d="{base}"/></clipPath></defs>')
    shade = ' fill-opacity=".6" transform="translate(0 8)" filter="url(#s)"'
    return doc(fill(base, "url(#t)") + f'<g clip-path="url(#k)">{fill(m.body() + m.play(), "#000", shade)}'
               + f'<path d="{base}" fill="none" stroke="url(#e)" stroke-width="5"/></g>'
               + fill(m.body(), "url(#c)") + fill(m.play(), "url(#p)"), defs=defs)


def glyph(crown=CREAM, m=None, red=RED):
    """不带底板，按外框裁成正方形。深色界面用奶白，浅色底用墨色。"""
    m = m or Mark()
    w, top = 2 * m.sx, m.tip + m.r                          # 冠尖倒圆后的实际最高点
    return doc(fill(m.body(), crown) + fill(m.play(), red),
               f"{n(m.cx - w / 2)} {n((top + m.base - w) / 2)} {n(w)} {n(w)}")


# 48 像素以下逐个尺寸对齐像素：横边、竖边都落在整像素上，缝正好 1 像素。
# 冠尖、冠顶下沿、底边、侧峰半宽、谷半宽、左片段右端、外张
PIXEL = {
    16: (1.0, 8, 14, 7.0, 3.1, 5, 7),
    20: (1.4, 10, 17, 8.6, 3.7, 7, 8),
    24: (2.0, 12, 20, 10.2, 4.3, 8, 9),
    28: (2.6, 14, 24, 12.0, 4.9, 9, 9),
    30: (3.2, 16, 26, 12.6, 5.2, 10, 10),
    32: (3.4, 17, 28, 13.4, 5.5, 11, 10),
    36: (4.2, 19, 31, 15.2, 6.2, 13, 10),
    40: (4.6, 21, 34, 16.8, 6.9, 14, 10),
}


def icon(size):
    """某个像素尺寸的图标。"""
    u = 512 / size
    if size in PIXEL:
        *px, flare = PIXEL[size]
        tip, yb, base, sx, vx, left = (v * u for v in px)
        return flat(Mark(tip=tip, base=base, g=u, sx=sx, vx=vx, flare=flare, r=.12 * u, yb=yb, left=left), SMALL_RED)
    if size > 96:
        return lit()
    # 中等尺寸比例不变，只把缝宽、冠顶下沿、底边和左片段右端挪到整像素上。
    g = round(Mark().g / u) * u
    m = Mark(g=g)
    yb, base, left = (round(v / u) * u for v in (m.yb, m.base, m.x))
    return lit(Mark(g=g, yb=yb, base=base, left=left))


def png(svg, size):
    import resvg_py
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, width=size, height=size))


def ico(sizes):
    """多尺寸 .ico。256 存 PNG，其余存 32 位位图，旧工具和 csc.exe 都认。"""
    from PIL import Image
    head, blobs, at = struct.pack("<HHH", 0, 1, len(sizes)), [], 6 + 16 * len(sizes)
    for size in sizes:
        data = png(icon(size), size)
        if size < 256:
            im = Image.open(io.BytesIO(data)).convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            row = (size + 31) // 32 * 4                     # 旧式透明遮罩，每行补齐到 4 字节
            bits = "".join("0" if a > 127 else "1" for a in im.getchannel("A").tobytes())
            mask = b"".join(int(bits[y * size:(y + 1) * size].ljust(row * 8, "0"), 2).to_bytes(row, "big") for y in range(size))
            data = (struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, size * size * 4 + len(mask), 0, 0, 0, 0)
                    + im.tobytes("raw", "BGRA") + mask)
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        blobs.append(data)
        at += len(data)
    return head + b"".join(blobs)


def main():
    here = pathlib.Path(__file__).resolve().parent
    app = here.parents[1] / "app"
    out = {
        # 125% 缩放下桌面图标是 60、任务栏是 30，150% 下任务栏是 36，缺了就会拿别的尺寸缩放，缝会糊。
        app / "app.ico": ico([16, 20, 24, 28, 30, 32, 36, 40, 48, 56, 60, 64, 72, 80, 96, 128, 192, 256]),
        app / "web/favicon.ico": ico([16, 20, 24, 28, 32, 40, 48, 64]),
        app / "web/ink-mark.svg": glyph(m=Mark(g=20), red=SMALL_RED).encode(),     # 界面里只有 19～30 像素，缝要宽一点才看得清
        here / "剪冠-黑底.svg": flat().encode(),
        here / "剪冠-黑底.png": png(lit(), 1024),
        here / "剪冠-无底板.svg": glyph().encode(),
        here / "剪冠-无底板-浅色底用.svg": glyph(INK).encode(),
    }
    for path, data in out.items():
        path.write_bytes(data)
        print(f"{len(data):>8}  {hashlib.sha256(data).hexdigest()}  {path.relative_to(app.parent).as_posix()}")


if __name__ == "__main__":
    main()
