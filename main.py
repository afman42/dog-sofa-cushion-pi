"""Original, wordless sofa crime scene. Python standard library, 2x supersampling."""
import math
import os
from pathlib import Path
import struct
import zlib

SIZE = 1024
SCALE = 2
INK = '#513a30'
TEAL = '#397b79'
GOLD = '#eab356'
CREAM = '#ffe6ab'


def rgb(color):
    if isinstance(color, str):
        return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    return color


class Canvas:
    def __init__(self):
        self.w = self.h = SIZE * SCALE
        self.pixels = bytearray(self.w * self.h * 3)

    def span(self, y, left, right, color, alpha=255):
        left, right = max(0, left), min(self.w - 1, right)
        if right < left or not 0 <= y < self.h:
            return
        start = (y * self.w + left) * 3
        end = (y * self.w + right + 1) * 3
        if alpha == 255:
            self.pixels[start:end] = bytes(color) * (right - left + 1)
        else:
            data = self.pixels
            inverse = 255 - alpha
            r, g, b = (c * alpha for c in color)
            for k in range(start, end, 3):
                data[k] = (data[k] * inverse + r + 127) // 255
                data[k + 1] = (data[k + 1] * inverse + g + 127) // 255
                data[k + 2] = (data[k + 2] * inverse + b + 127) // 255

    def polygon(self, points, color, alpha=255):
        points = [(x * SCALE, y * SCALE) for x, y in points]
        buckets = {}
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            if y0 == y1:
                continue
            if y0 > y1:
                x0, x1, y0, y1 = x1, x0, y1, y0
            first = max(0, math.ceil(y0 - .5))
            stop = min(self.h, math.ceil(y1 - .5))
            if first >= stop:
                continue
            slope = (x1 - x0) / (y1 - y0)
            edge = [stop, x0 + (first + .5 - y0) * slope, slope]
            buckets.setdefault(first, []).append(edge)
        if not buckets:
            return
        color = rgb(color)
        active = []
        last = max(e[0] for edges in buckets.values() for e in edges)
        for y in range(min(buckets), last):
            active = [e for e in active if e[0] > y]
            active.extend(buckets.get(y, ()))
            active.sort(key=lambda e: e[1])
            for i in range(0, len(active) - 1, 2):
                self.span(y, math.ceil(active[i][1] - .5),
                          math.ceil(active[i + 1][1] - .5) - 1, color, alpha)
            for edge in active:
                edge[1] += edge[2]

    def ellipse(self, x, y, rx, ry, color, alpha=255):
        x, y, rx, ry = (v * SCALE for v in (x, y, rx, ry))
        if rx <= 0 or ry <= 0:
            return
        color = rgb(color)
        for row in range(max(0, math.ceil(y - ry - .5)),
                         min(self.h, math.ceil(y + ry - .5))):
            dy = (row + .5 - y) / ry
            half = rx * math.sqrt(max(0, 1 - dy * dy))
            self.span(row, math.ceil(x - half - .5),
                      math.ceil(x + half - .5) - 1, color, alpha)

    def line(self, points, color=INK, width=8, alpha=255, closed=False):
        if closed:
            points = points + points[:1]
        radius = width / 2
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            distance = math.hypot(x1 - x0, y1 - y0)
            if not distance:
                continue
            nx, ny = -(y1 - y0) * radius / distance, (x1 - x0) * radius / distance
            self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                          (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color, alpha)
        for x, y in points:
            self.ellipse(x, y, radius, radius, color, alpha)

    def shape(self, points, fill, stroke=INK, width=8, alpha=255):
        self.polygon(points, fill, alpha)
        if stroke and width:
            self.line(points, stroke, width, closed=True)

    def oval(self, x, y, rx, ry, fill, stroke=INK, width=8, alpha=255):
        if stroke and width:
            self.ellipse(x, y, rx + width / 2, ry + width / 2, stroke)
        self.ellipse(x, y, rx, ry, fill, alpha)

    def png(self):
        # Exact 2x2 box filter; no resampling library or platform-dependent codec.
        w, high, source = SIZE, self.w, self.pixels
        rows = bytearray((w * 3 + 1) * w)
        for y in range(w):
            target = y * (w * 3 + 1) + 1
            top, bottom = y * 2 * high * 3, (y * 2 + 1) * high * 3
            for x in range(w):
                a, b = top + x * 6, bottom + x * 6
                for channel in range(3):
                    rows[target] = (source[a + channel] + source[a + 3 + channel]
                                    + source[b + channel] + source[b + 3 + channel] + 2) // 4
                    target += 1

        def chunk(kind, data):
            return (struct.pack('>I', len(data)) + kind + data
                    + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))

        return (b'\x89PNG\r\n\x1a\n'
                + chunk(b'IHDR', struct.pack('>IIBBBBB', w, w, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b''))


def path(*commands):
    """Flatten M/L/Q/C Beziers in final-pixel coordinates."""
    points = []
    current = (0, 0)
    for command in commands:
        op, *v = command
        if op in ('M', 'L'):
            current = (v[0], v[1])
            points.append(current)
            continue
        controls = [current] + list(zip(v[::2], v[1::2]))
        length = sum(math.dist(a, b) for a, b in zip(controls, controls[1:]))
        steps = max(4, math.ceil(length / 9))
        x0, y0 = current
        for i in range(1, steps + 1):
            t, u = i / steps, 1 - i / steps
            if op == 'Q':
                x1, y1, x2, y2 = v
                p = (u*u*x0 + 2*u*t*x1 + t*t*x2,
                     u*u*y0 + 2*u*t*y1 + t*t*y2)
            elif op == 'C':
                x1, y1, x2, y2, x3, y3 = v
                p = (u**3*x0 + 3*u*u*t*x1 + 3*u*t*t*x2 + t**3*x3,
                     u**3*y0 + 3*u*u*t*y1 + 3*u*t*t*y2 + t**3*y3)
            else:
                raise ValueError('Unknown path command')
            points.append(p)
        current = points[-1]
    return points


def draw(c, fill, *commands, stroke=INK, width=8, alpha=255):
    c.shape(path(*commands), fill, stroke, width, alpha)


def curve(c, *commands, color=INK, width=6):
    c.line(path(*commands), color, width)


def puff(c, x, y, size=25, tilt=0):
    """One continuous scalloped silhouette, not separate outlined bubbles."""
    outline = path(('M', -.94, .20),
                   ('C', -1.22, -.05, -.98, -.48, -.62, -.38),
                   ('C', -.63, -.96, -.04, -.96, .14, -.58),
                   ('C', .48, -.89, .97, -.51, .81, -.15),
                   ('C', 1.29, -.10, 1.16, .54, .75, .53),
                   ('C', .52, .94, .04, .76, -.10, .60),
                   ('C', -.46, .85, -.89, .65, -.77, .42),
                   ('C', -.98, .48, -1.12, .30, -.94, .20))
    # Unit paths need more samples than their tiny coordinate scale suggests.
    cosine, sine = math.cos(tilt), math.sin(tilt)

    def transform(points):
        return [(x + size * (a * cosine - b * sine),
                 y + size * (a * sine + b * cosine) * .78) for a, b in points]

    c.shape(transform(outline), '#fff9e9', '#819390', 2)
    shade = path(('M', -.94, .20), ('Q', -.66, .47, -.43, .28),
                 ('Q', -.11, .61, .18, .35), ('Q', .52, .65, .75, .33),
                 ('Q', .99, .37, 1.07, .16), ('Q', 1.11, .58, .75, .53),
                 ('C', .52, .94, .04, .76, -.10, .60),
                 ('C', -.46, .85, -.89, .65, -.77, .42),
                 ('Q', -1.04, .47, -.94, .20))
    c.polygon(transform(shade), '#dbe2d9')
    if size >= 23:
        c.line(transform(path(('M', -.44, -.39), ('Q', -.37, -.64, -.16, -.49))),
               '#ffffff', max(2, size * .09))


def background(c):
    top, bottom = rgb('#fff2d9'), rgb('#ecd4af')
    for y in range(c.h):
        t = min(1, y / (c.h * .75))
        color = tuple(round(a * (1-t) + b*t) for a, b in zip(top, bottom))
        c.span(y, 0, c.w - 1, color)
    # Broad, quiet architectural arch; no decorative lettering or symbols.
    draw(c, '#f0c6a0', ('M', 178, 735), ('L', 178, 344),
         ('C', 178, 31, 845, 31, 845, 344), ('L', 845, 735), stroke=None)
    draw(c, '#f6d6b5', ('M', 214, 735), ('L', 214, 347),
         ('C', 214, 95, 808, 95, 808, 347), ('L', 808, 735), stroke=None)
    c.polygon([(0, 729), (1024, 729), (1024, 1024), (0, 1024)], '#cf976a')
    c.polygon([(0, 746), (1024, 746), (1024, 777), (0, 777)], '#dca879')
    c.polygon([(0, 726), (1024, 726), (1024, 744), (0, 744)], '#f9dfb6')
    c.line([(0, 744), (1024, 744)], '#a77b59', 3)
    for y in (807, 901, 1004):
        c.line([(0, y), (1024, y)], '#b57d57', 2)
    for x, y0, y1 in ((179, 746, 807), (866, 746, 807), (69, 807, 901),
                       (952, 807, 901), (239, 901, 1004), (820, 901, 1004)):
        c.line([(x, y0), (x - 17, y1)], '#b57d57', 2)
    c.ellipse(516, 915, 437, 83, '#785b46', 30)
    c.oval(515, 866, 433, 121, '#a95b46', '#805447', 3)
    c.oval(515, 863, 415, 106, '#2e6868', '#dfb380', 3)
    c.ellipse(516, 858, 389, 88, '#397978')
    curve(c, ('M', 145, 890), ('C', 239, 983, 780, 989, 899, 893),
          color='#ce8862', width=3)


def sofa(c):
    c.ellipse(514, 760, 425, 41, '#694c40', 34)
    for x in (173, 840):
        draw(c, '#915b38', ('M', x-18, 715), ('L', x+18, 715),
             ('L', x+9, 790), ('Q', x-4, 799, x-16, 788), ('L', x-22, 733), width=6)
        c.line([(x-9, 743), (x-8, 779)], '#c58e58', 5)
    draw(c, '#347875', ('M', 120, 611), ('L', 120, 401),
         ('C', 119, 340, 150, 312, 216, 312), ('L', 807, 312),
         ('C', 874, 312, 906, 341, 905, 405), ('L', 905, 622), width=9)
    draw(c, '#51928a', ('M', 153, 519), ('L', 153, 407),
         ('Q', 151, 344, 215, 344), ('L', 799, 344),
         ('Q', 872, 342, 872, 409), ('L', 872, 526), stroke=None)
    curve(c, ('M', 178, 412), ('Q', 176, 369, 221, 370), ('L', 797, 370),
          ('Q', 849, 369, 846, 413), color='#7aafa0', width=5)
    curve(c, ('M', 510, 359), ('L', 510, 520), color='#306a68', width=5)
    draw(c, '#2c6667', ('M', 128, 615), ('L', 898, 615), ('L', 891, 716),
         ('Q', 886, 753, 841, 753), ('L', 187, 753),
         ('Q', 135, 753, 132, 715), width=9)
    curve(c, ('M', 170, 719), ('Q', 508, 742, 854, 716), color='#528f84', width=4)
    # Intact cushion, visibly tidy; torn cushion remains exposed at dog's right.
    draw(c, '#5e9c91', ('M', 179, 532), ('Q', 192, 516, 235, 518),
         ('L', 490, 518), ('Q', 516, 523, 515, 552), ('L', 514, 625),
         ('Q', 505, 648, 476, 649), ('L', 202, 645),
         ('Q', 178, 644, 175, 617), ('L', 179, 532), width=7)
    curve(c, ('M', 197, 611), ('Q', 337, 627, 494, 612), color='#397a75', width=4)
    curve(c, ('M', 202, 540), ('Q', 339, 529, 477, 541), color='#8cb8a6', width=4)
    draw(c, '#5a998d', ('M', 545, 531), ('Q', 573, 512, 606, 520),
         ('L', 812, 520), ('Q', 854, 520, 860, 552), ('L', 863, 620),
         ('Q', 847, 648, 817, 649), ('L', 560, 646),
         ('Q', 532, 641, 534, 612), ('L', 545, 531), width=7)
    curve(c, ('M', 560, 624), ('Q', 685, 645, 840, 622), color='#326e6b', width=4)
    # Broad dark rupture stays exposed around the pale stuffing at thumbnail size.
    c.shape([(665, 536), (695, 550), (716, 527), (741, 551), (763, 530),
             (782, 550), (825, 536), (814, 575), (841, 595), (812, 615),
             (791, 644), (759, 620), (734, 642), (712, 620), (674, 634),
             (687, 594), (665, 578)], '#1c3432', INK, 6)
    for x, y, s, t in ((731, 581, 24, -.2), (775, 583, 27, .3),
                        (809, 607, 25, -.3), (788, 627, 19, .3),
                        (835, 649, 23, .2)):
        puff(c, x, y, s, t)
    # Filling hangs over the seat lip, making the rupture readable when small.
    for x, y, s, t in ((798, 549, 20, -.3), (825, 570, 23, .4),
                        (847, 593, 17, -.2), (811, 665, 19, .3)):
        puff(c, x, y, s, t)
    curve(c, ('M', 797, 619), ('Q', 815, 638, 806, 652),
          color='#fffae8', width=7)
    c.shape([(674, 548), (701, 560), (715, 544), (718, 572), (699, 581)],
            '#8fb8a2', INK, 3)
    c.shape([(759, 610), (783, 632), (796, 611), (775, 600)], '#74a68f', INK, 3)
    for a, b in (((679, 554), (669, 543)), ((693, 573), (682, 569)),
                 ((802, 557), (817, 545)), ((811, 583), (828, 579)),
                 ((787, 635), (794, 648))):
        c.line([a, b], '#d3d8af', 2)
    for x in (128, 896):
        draw(c, '#3b7f79', ('M', x-48, 572), ('L', x-48, 520),
             ('C', x-47, 451, x+47, 449, x+49, 516), ('L', x+49, 692),
             ('Q', x+49, 725, x+18, 729), ('L', x-16, 729),
             ('Q', x-48, 722, x-48, 692), ('L', x-48, 572), width=9)
        c.ellipse(x-7, 515, 28, 23, '#68a296')
        curve(c, ('M', x-23, 568), ('L', x-23, 681), ('Q', x-22, 699, x-5, 700),
              color='#55988c', width=5)
    puff(c, 847, 378, 15, .2)
    puff(c, 893, 491, 20, -.2)
    puff(c, 188, 465, 13, .4)


def fluff(c):
    # Deterministic hand-placed clusters leave a clear silhouette around the face.
    c.ellipse(544, 866, 251, 57, '#173e3c', 51)
    clumps = [(161, 813, 31, .2), (215, 847, 24, -.3), (137, 908, 22, .4),
              (257, 925, 30, -.1), (320, 941, 17, .2), (187, 949, 13, 0),
              (239, 774, 21, .3), (277, 815, 16, -.4), (335, 775, 27, .1),
              (814, 711, 33, -.3), (864, 765, 26, .1), (782, 768, 25, .5),
              (903, 833, 29, -.4), (852, 874, 25, .2), (923, 920, 19, -.2),
              (812, 940, 29, .1), (722, 921, 21, -.1), (629, 950, 17, .2),
              (824, 681, 16, .2), (873, 697, 12, -.1), (750, 681, 19, -.4),
              (714, 727, 13, .2), (301, 691, 18, -.2), (170, 723, 12, .2),
              (287, 583, 15, .3), (239, 631, 10, -.3), (828, 441, 14, -.4),
              (766, 483, 21, .3), (880, 576, 12, -.3), (718, 410, 12, .1)]
    for x, y, s, t in clumps:
        if y > 750:
            c.ellipse(x+4, y+s*.53, s*1.15, s*.24, '#1c4240', 36)
        puff(c, x, y, s, t)
    # Loose fibers: deliberate curves, never glyphs or motion-line punctuation.
    for x, y in ((207, 892), (302, 892), (895, 950), (750, 849), (882, 657),
                 (258, 714), (767, 376), (868, 466), (215, 532)):
        curve(c, ('M', x-5, y+4), ('Q', x+5, y-6, x+12, y-1),
              color='#fff8df', width=4)
    # Abandoned cushion-cover scrap, showing hollow dark interior.
    draw(c, '#427e76', ('M', 696, 832), ('Q', 751, 804, 810, 817),
         ('L', 803, 845), ('L', 827, 855), ('L', 813, 875), ('L', 838, 896),
         ('Q', 775, 925, 701, 891), ('L', 716, 870), ('L', 692, 857),
         ('L', 709, 847), ('L', 696, 832), width=6)
    draw(c, '#234f4c', ('M', 710, 841), ('Q', 748, 829, 792, 835),
         ('L', 778, 866), ('Q', 738, 866, 711, 858), width=4)
    curve(c, ('M', 727, 886), ('Q', 773, 905, 808, 892), color='#78a18d', width=3)
    puff(c, 790, 859, 29, -.3)
    puff(c, 822, 891, 23, .2)
    puff(c, 772, 916, 16, -.4)


def dog(c):
    # Feathered tail curls on the right, framing instead of hiding the torn seat.
    draw(c, '#ce8e3d', ('M', 603, 819),
         ('C', 645, 833, 727, 813, 734, 766),
         ('C', 731, 745, 700, 744, 680, 755),
         ('C', 705, 704, 771, 706, 785, 754),
         ('C', 795, 801, 762, 850, 695, 867),
         ('L', 659, 882), ('L', 665, 864), ('L', 628, 874),
         ('L', 633, 856), ('L', 606, 857), width=9)
    draw(c, '#ffe4a2', ('M', 680, 755), ('C', 705, 704, 771, 706, 785, 754),
         ('Q', 767, 737, 751, 752), ('L', 738, 741), ('L', 736, 762),
         ('Q', 716, 738, 680, 755), stroke=None)
    curve(c, ('M', 666, 842), ('Q', 742, 838, 762, 793), color='#f1bb62', width=5)
    # Seated body, two haunches, broad cream bib, straight ceremonial front legs.
    draw(c, GOLD, ('M', 402, 481), ('C', 377, 519, 366, 588, 365, 651),
         ('C', 336, 698, 315, 758, 327, 821), ('C', 335, 859, 392, 879, 449, 871),
         ('L', 566, 873), ('C', 633, 884, 672, 858, 675, 818),
         ('C', 681, 755, 654, 696, 628, 655),
         ('C', 629, 583, 599, 514, 567, 485), width=9)
    draw(c, '#d69742', ('M', 602, 586), ('C', 630, 670, 610, 720, 626, 788),
         ('Q', 633, 826, 603, 862), ('Q', 673, 875, 675, 818),
         ('C', 681, 755, 654, 696, 628, 655), ('Q', 630, 622, 602, 586), stroke=None)
    draw(c, '#f9cd77', ('M', 378, 650), ('Q', 329, 718, 343, 793),
         ('Q', 352, 828, 387, 831), ('Q', 360, 775, 401, 723), stroke=None)
    curve(c, ('M', 368, 756), ('Q', 399, 710, 426, 758), width=6, color='#a06a35')
    curve(c, ('M', 577, 760), ('Q', 609, 716, 635, 763), width=6, color='#a06a35')
    draw(c, CREAM, ('M', 420, 483), ('Q', 491, 515, 555, 479),
         ('Q', 580, 532, 582, 590), ('L', 568, 578),
         ('Q', 579, 638, 554, 681), ('L', 540, 660),
         ('L', 521, 717), ('L', 500, 699), ('L', 482, 725),
         ('L', 464, 698), ('L', 446, 708), ('Q', 407, 637, 412, 581),
         ('L', 394, 591), ('Q', 393, 527, 420, 483), stroke=None)
    draw(c, '#fff0c2', ('M', 439, 523), ('Q', 488, 547, 547, 518),
         ('Q', 558, 579, 541, 617), ('L', 524, 602), ('L', 507, 644),
         ('L', 490, 629), ('L', 466, 655), ('Q', 430, 603, 439, 523), stroke=None)
    c.oval(359, 853, 53, 30, '#e3a74d', INK, 8)
    c.oval(628, 855, 52, 29, '#e3a74d', INK, 8)
    curve(c, ('M', 333, 854), ('Q', 331, 865, 335, 870), width=4, color='#a46c36')
    curve(c, ('M', 352, 854), ('L', 352, 873), width=4, color='#a46c36')
    curve(c, ('M', 636, 858), ('L', 636, 876), width=4, color='#a46c36')
    curve(c, ('M', 654, 857), ('L', 653, 871), width=4, color='#a46c36')
    # Evidence under the planted left front paw, clearly compressed by its weight.
    c.ellipse(425, 900, 72, 17, '#1b4341', 55)
    puff(c, 418, 879, 56, -.12)
    draw(c, '#f1be62', ('M', 411, 634), ('Q', 407, 685, 411, 737),
         ('L', 406, 836), ('Q', 377, 848, 383, 868),
         ('Q', 394, 891, 443, 884), ('Q', 464, 882, 466, 865),
         ('L', 471, 738), ('L', 470, 683), stroke=INK, width=8)
    draw(c, '#ffe0a0', ('M', 420, 662), ('Q', 415, 747, 420, 837),
         ('Q', 408, 842, 403, 854), ('Q', 416, 865, 436, 859),
         ('L', 444, 729), ('L', 444, 690), stroke=None)
    draw(c, '#efba5e', ('M', 523, 683), ('L', 521, 740), ('L', 526, 855),
         ('Q', 518, 885, 551, 890), ('Q', 602, 896, 609, 872),
         ('Q', 610, 851, 583, 844), ('L', 579, 729),
         ('Q', 584, 674, 574, 639), width=8)
    draw(c, '#ffe0a0', ('M', 535, 696), ('L', 539, 838),
         ('Q', 532, 860, 546, 864), ('Q', 559, 869, 566, 858),
         ('L', 558, 735), ('L', 558, 686), stroke=None)
    for x, y in ((408, 863), (433, 864), (552, 868), (577, 868)):
        curve(c, ('M', x, y), ('Q', x-3, y+8, x, y+13), width=4, color='#9d6a38')
    # Ears sit behind a large head. Neck intentionally long: chin held high.
    draw(c, '#b87531', ('M', 386, 302), ('C', 329, 291, 306, 337, 314, 403),
         ('L', 308, 458), ('L', 321, 452), ('Q', 307, 492, 337, 518),
         ('Q', 366, 538, 395, 500), ('L', 423, 371), width=9)
    draw(c, '#d49742', ('M', 352, 337), ('Q', 319, 382, 331, 461),
         ('L', 342, 449), ('Q', 328, 488, 350, 493),
         ('Q', 366, 480, 374, 438), ('L', 390, 349), stroke=None)
    draw(c, '#ba7832', ('M', 568, 303), ('C', 619, 288, 653, 328, 653, 383),
         ('L', 663, 448), ('L', 651, 443), ('Q', 672, 489, 642, 511),
         ('Q', 603, 532, 580, 482), ('L', 550, 361), width=9)
    draw(c, '#d99b43', ('M', 603, 331), ('C', 635, 333, 634, 376, 640, 408),
         ('L', 644, 461), ('L', 631, 447), ('Q', 646, 489, 626, 491),
         ('Q', 608, 475, 603, 437), stroke=None)
    # Crown, soft cheeks and tiny retriever feathering, all in one silhouette.
    draw(c, '#edb65b', ('M', 366, 359),
         ('C', 354, 318, 380, 276, 419, 268),
         ('L', 414, 254), ('Q', 438, 255, 448, 261),
         ('Q', 494, 237, 541, 263), ('L', 555, 255), ('L', 553, 274),
         ('C', 592, 288, 614, 320, 610, 360),
         ('Q', 614, 389, 603, 412), ('L', 617, 421), ('L', 601, 432),
         ('L', 611, 447), ('L', 590, 450),
         ('C', 571, 484, 541, 506, 494, 509),
         ('C', 447, 510, 406, 484, 391, 457),
         ('L', 374, 460), ('L', 380, 442), ('L', 363, 437),
         ('L', 375, 421), ('Q', 359, 394, 366, 359), width=9)
    draw(c, '#f7ca78', ('M', 381, 357), ('Q', 380, 294, 438, 287),
         ('Q', 490, 265, 547, 288), ('Q', 502, 286, 472, 319),
         ('Q', 430, 310, 410, 349), ('L', 397, 391),
         ('Q', 379, 389, 381, 357), stroke=None)
    draw(c, '#d99b43', ('M', 578, 335), ('Q', 604, 381, 587, 410),
         ('L', 599, 422), ('L', 579, 434), ('Q', 569, 476, 531, 490),
         ('Q', 593, 479, 590, 450), ('L', 611, 447),
         ('L', 601, 432), ('L', 617, 421), ('L', 603, 412),
         ('Q', 616, 365, 578, 335), stroke=None)
    # Lifted cream muzzle, asymmetric closed-mouth smirk.
    draw(c, '#ffdfa0', ('M', 438, 385), ('Q', 409, 379, 401, 404),
         ('C', 383, 439, 422, 469, 454, 458),
         ('C', 478, 486, 539, 481, 560, 449),
         ('Q', 578, 421, 549, 404), ('Q', 521, 389, 501, 403),
         ('Q', 468, 382, 438, 385), stroke=None)
    c.ellipse(438, 412, 30, 25, '#ffedbe')
    c.ellipse(517, 425, 30, 23, '#ffe7ad')
    # Wide pale wedges to the right of both pupils make the averted gaze
    # survive thumbnail reduction. Low lids keep the innocent look smug.
    draw(c, '#fff5dc', ('M', 397, 350), ('Q', 420, 340, 447, 352),
         ('Q', 438, 381, 416, 375), ('Q', 401, 371, 397, 350), width=4)
    draw(c, '#fff5dc', ('M', 509, 343), ('Q', 534, 333, 560, 346),
         ('Q', 551, 374, 529, 368), ('Q', 513, 365, 509, 343), width=4)
    c.ellipse(408, 357, 7.5, 10, '#4f382d')
    c.ellipse(520, 350, 7.5, 10, '#4f382d')
    c.ellipse(405, 352, 2.5, 3, '#fffdf0')
    c.ellipse(517, 345, 2.5, 3, '#fffdf0')
    curve(c, ('M', 396, 350), ('Q', 420, 340, 447, 352), width=7)
    curve(c, ('M', 508, 343), ('Q', 534, 333, 560, 346), width=7)
    curve(c, ('M', 394, 322), ('Q', 405, 296, 433, 313), color='#81522e', width=7)
    curve(c, ('M', 516, 310), ('Q', 542, 300, 558, 323), color='#81522e', width=7)
    draw(c, '#47362e', ('M', 440, 388), ('Q', 455, 377, 484, 386),
         ('Q', 495, 391, 485, 404), ('L', 466, 418),
         ('Q', 459, 422, 451, 414), ('L', 438, 402),
         ('Q', 432, 394, 440, 388), width=4)
    c.ellipse(455, 390, 11, 4, '#8c7760')
    curve(c, ('M', 465, 416), ('L', 467, 431),
          ('C', 479, 444, 515, 449, 534, 429), width=5)
    curve(c, ('M', 530, 422), ('Q', 538, 427, 539, 436), width=4)
    curve(c, ('M', 472, 469), ('Q', 494, 477, 513, 468), color='#bc8643', width=3)
    for x, y in ((424, 422), (436, 430), (421, 437), (513, 412), (525, 416)):
        c.ellipse(x, y, 2, 2, '#be8c50')
    curve(c, ('M', 379, 395), ('L', 385, 405), color='#c58b40', width=4)
    curve(c, ('M', 586, 386), ('L', 580, 399), color='#bd8038', width=4)
    # Ear feathering clarifies long floppy retriever ears beside the raised chin.
    curve(c, ('M', 344, 394), ('Q', 333, 431, 344, 457),
          color='#a86b30', width=4)
    curve(c, ('M', 625, 371), ('Q', 638, 402, 633, 430),
          color='#a86b30', width=4)
    curve(c, ('M', 441, 505), ('Q', 490, 533, 546, 500),
          color='#fff0c2', width=7)
    # Oversized crown evidence breaks the head silhouette, legible at 128px.
    c.ellipse(485, 267, 33, 8, '#a9753c', 65)
    puff(c, 485, 252, 43, -.12)
    curve(c, ('M', 507, 268), ('Q', 521, 276, 514, 289),
          color='#fff9e9', width=5)
    puff(c, 644, 423, 24, .35)


def details(c):
    # Stuffing caught between toes bridges the paw edge to its compressed puff.
    curve(c, ('M', 433, 873), ('Q', 445, 882, 440, 895),
          color='#fff9e9', width=6)
    puff(c, 433, 871, 15, -.3)
    puff(c, 390, 900, 17, .2)
    puff(c, 472, 936, 26, -.2)
    puff(c, 551, 944, 16, .3)
    puff(c, 668, 899, 28, .1)
    puff(c, 365, 935, 11, -.3)
    curve(c, ('M', 445, 889), ('Q', 454, 896, 451, 904), color='#fff8e7', width=3)
    curve(c, ('M', 606, 917), ('Q', 613, 908, 621, 912), color='#fff8e7', width=3)


def main():
    canvas = Canvas()
    background(canvas)
    sofa(canvas)
    fluff(canvas)
    dog(canvas)
    details(canvas)
    output = Path(os.environ.get('MAKEFUN_OUTPUT_DIR', '/output'))
    output.mkdir(parents=True, exist_ok=True)
    destination = output / 'entry.png'
    destination.write_bytes(canvas.png())
    destination.chmod(0o644)


if __name__ == '__main__':
    main()
