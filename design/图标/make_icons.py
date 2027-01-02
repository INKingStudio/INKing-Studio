"""把设计稿「C27 墨滴留白」的红滴黑冠做成软件要用的图标文件。

这个文件夹里的三个 SVG 是设计者的原稿，没有改过。以后换设计，替换它们再重跑。
  C27_红滴黑冠_标准.svg        64 像素以上用
  C27_红滴黑冠_小尺寸.svg      30～60 像素用，细浪尖合并了
  C27_红滴黑冠_极小尺寸.svg    28 像素以下用，播放键更大，水珠是圆点

运行：python design/图标/make_icons.py      （需要 pip install resvg-py pillow，打包和运行软件都用不到）

写出：
  app/app.ico               程序、安装器和快捷方式的图标
  app/web/favicon.ico       软件窗口和任务栏的图标（窗口由浏览器打开，显示的是网页图标）
  app/web/ink-mark.svg      界面里的标志，不带底板
  C27_红滴黑冠_底板.png      1024 像素的成品
  C27_红滴黑冠_头像.png      1024 像素，底色铺满，GitHub 组织头像用（网站会自己切圆角）
改完要把前三个文件的 SHA-256 填进 tests/audit_package.py 的 ASSETS，运行时会打印出来。
"""
import hashlib
import io
import pathlib
import re
import struct

HERE = pathlib.Path(__file__).resolve().parent
PAPER = "#fbfaf7"                               # 底板，设计稿里的米白
ON_DARK = {"#101013": "#fff5df"}                # 界面是深色的，黑冠放上去看不见，换成和字标一样的米白

# 图形在底板上的位置照设计稿的 ICO：宽占 84%（极小尺寸 87.5%），左右居中，整体上移 2.2%，圆角 20.5%。
# 48 像素以下在这个位置附近逐个尺寸挪过，让播放键的竖边和冠底落在整像素上，不然边缘发糊。
# 用哪份原稿、原稿的一个单位画成多少像素、左、上
SMALL = {
    16: ("极小尺寸", .0866, .7159, .6598),
    20: ("极小尺寸", .1061, 1.5283, .6616),
    24: ("极小尺寸", .1273, 2.2339, 1.3939),
    28: ("极小尺寸", .16, 1.239, .3576),
    30: ("小尺寸", .1638, 1.5004, 1.2662),
    32: ("小尺寸", .1638, 2.5004, 2.2662),
    36: ("小尺寸", .1871, 3.0062, 1.7464),
    40: ("小尺寸", .2037, 3.9428, 2.2413),
    48: ("小尺寸", .2558, 3.6045, 2.3772),
}


def place(size):
    if size in SMALL:
        return SMALL[size]
    kind, base = ("标准", 149.65) if size >= 64 else ("小尺寸", 151)
    k = .84 * size / 160
    x = (size - 160 * k) / 2
    y = x - .022 * size
    if size < 128:                              # 大小不变，只挪到整像素
        x = round(x + 64.1 * k) - 64.1 * k      # 64.1 是播放键的竖边，base 是冠底
        y = round(y + base * k) - base * k
    return kind, k, x, y


def art(kind, recolor={}):
    """原稿里的三块图形：墨滴、王冠、水珠。画布 160×160。"""
    text = (HERE / f"C27_红滴黑冠_{kind}.svg").read_text(encoding="utf-8")
    parts = re.findall(r'fill="(#\w{6})" d="([^"]+)"', text)
    return "".join(f'<path fill="{recolor.get(c, c)}" fill-rule="evenodd" d="{d}"/>' for c, d in parts)


def doc(body, size):
    """整个文件不带换行：仓库检出时会把换行统一成 CRLF，那样指纹就变了。"""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">{body}</svg>'


def icon(size, corner=.205):
    """某个像素尺寸的图标。corner 给 0 就是底色铺满的方形。"""
    kind, k, x, y = place(size)
    return doc(f'<rect width="{size}" height="{size}" rx="{size * corner}" fill="{PAPER}"/>'
               f'<g transform="translate({x} {y}) scale({k})">{art(kind)}</g>', size)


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
    app = HERE.parents[1] / "app"
    out = {
        # 125% 缩放下桌面图标是 60、任务栏是 30，150% 下任务栏是 36，缺了就会拿别的尺寸缩放，图会糊。
        app / "app.ico": ico([16, 20, 24, 28, 30, 32, 36, 40, 48, 56, 60, 64, 72, 80, 96, 128, 192, 256]),
        app / "web/favicon.ico": ico([16, 20, 24, 28, 32, 40, 48, 64]),
        app / "web/ink-mark.svg": doc(art("小尺寸", ON_DARK), 160).encode(),     # 界面里只有 19～30 像素
        HERE / "C27_红滴黑冠_底板.png": png(icon(1024), 1024),
        HERE / "C27_红滴黑冠_头像.png": png(icon(1024, 0), 1024),
    }
    for path, data in out.items():
        path.write_bytes(data)
        print(f"{len(data):>8}  {hashlib.sha256(data).hexdigest()}  {path.relative_to(app.parent).as_posix()}")


if __name__ == "__main__":
    main()
