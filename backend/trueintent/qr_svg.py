"""Pure-Python ISO/IEC 18004 Byte-Mode QR Code encoder & SVG renderer (Versions 1-10, ECC-L)."""

from __future__ import annotations

from html import escape

# Version specs for ECC Level L (total_codewords, data_codewords, blocks: list[(count, data_per_block, ecc_per_block)])
_VERSION_SPECS: dict[int, tuple[int, list[tuple[int, int, int]], list[int]]] = {
    1: (26, [(1, 19, 7)], []),
    2: (44, [(1, 34, 10)], [6, 18]),
    3: (70, [(1, 55, 15)], [6, 22]),
    4: (100, [(1, 80, 20)], [6, 26]),
    5: (134, [(1, 108, 26)], [6, 30]),
    6: (172, [(2, 68, 18)], [6, 34]),
    7: (196, [(2, 78, 20)], [6, 22, 38]),
    8: (242, [(2, 97, 24)], [6, 24, 42]),
    9: (292, [(2, 116, 30)], [6, 26, 46]),
    10: (346, [(2, 68, 18), (2, 69, 18)], [6, 28, 50]),
}

# GF(256) lookup tables with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D)
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        factor = [1, _EXP[i]]
        nxt = [0] * (len(poly) + 1)
        for pi, pv in enumerate(poly):
            for fi, fv in enumerate(factor):
                nxt[pi + fi] ^= _gf_mul(pv, fv)
        poly = nxt
    return poly


def rs_encode(data: list[int], ecc_count: int) -> list[int]:
    """Compute systematic Reed-Solomon error correction codewords over GF(256)."""
    gen = _rs_generator(ecc_count)
    buf = list(data) + [0] * ecc_count
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data) :]


def _choose_version(byte_len: int) -> int:
    for ver, (_, blocks, _) in _VERSION_SPECS.items():
        data_cw = sum(cnt * d for cnt, d, _ in blocks)
        header_bits = 4 + (8 if ver < 10 else 16)
        max_bytes = (data_cw * 8 - header_bits) // 8
        if byte_len <= max_bytes:
            return ver
    raise ValueError(f"二维码内容过长（{byte_len} 字节），当前支持最多 271 字节")


def _encode_data_codewords(raw_bytes: bytes, version: int) -> list[int]:
    _, blocks, _ = _VERSION_SPECS[version]
    total_data_cw = sum(cnt * d for cnt, d, _ in blocks)
    bits: list[int] = []

    def push_bits(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Byte mode = 0100
    push_bits(0b0100, 4)
    push_bits(len(raw_bytes), 8 if version < 10 else 16)
    for b in raw_bytes:
        push_bits(b, 8)

    capacity_bits = total_data_cw * 8
    terminator_len = min(4, capacity_bits - len(bits))
    bits.extend([0] * terminator_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    cw = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for b in bits[i : i + 8]:
            byte_val = (byte_val << 1) | b
        cw.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    idx = 0
    while len(cw) < total_data_cw:
        cw.append(pad_bytes[idx % 2])
        idx += 1
    return cw


def _interleave_blocks(data_cw: list[int], version: int) -> list[int]:
    _, block_specs, _ = _VERSION_SPECS[version]
    data_blocks: list[list[int]] = []
    ecc_blocks: list[list[int]] = []
    offset = 0
    for count, d_len, e_len in block_specs:
        for _ in range(count):
            blk = data_cw[offset : offset + d_len]
            offset += d_len
            data_blocks.append(blk)
            ecc_blocks.append(rs_encode(blk, e_len))

    result: list[int] = []
    max_d = max(len(b) for b in data_blocks)
    for i in range(max_d):
        for b in data_blocks:
            if i < len(b):
                result.append(b[i])
    max_e = max(len(b) for b in ecc_blocks)
    for i in range(max_e):
        for b in ecc_blocks:
            if i < len(b):
                result.append(b[i])
    return result


def _bch_format_bits(mask: int) -> int:
    # ECC Level L = 0b01
    data = (0b01 << 3) | (mask & 0b111)
    rem = data << 10
    for shift in range(4, -1, -1):
        if (rem >> (shift + 10)) & 1:
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def _bch_version_bits(version: int) -> int:
    rem = version << 12
    for shift in range(5, -1, -1):
        if (rem >> (shift + 12)) & 1:
            rem ^= 0x1F25 << shift
    return (version << 12) | rem


def _build_function_grid(version: int) -> tuple[list[list[bool]], list[list[bool]]]:
    n = 17 + 4 * version
    modules = [[False] * n for _ in range(n)]
    is_func = [[False] * n for _ in range(n)]

    def set_func(r: int, c: int, val: bool) -> None:
        modules[r][c] = val
        is_func[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < n and 0 <= c < n:
                    val = (
                        0 <= dr <= 6
                        and 0 <= dc <= 6
                        and (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                    )
                    set_func(r, c, val)

    place_finder(0, 0)
    place_finder(0, n - 7)
    place_finder(n - 7, 0)

    # Alignment patterns
    centers = _VERSION_SPECS[version][2]
    for cr in centers:
        for cc in centers:
            if is_func[cr][cc]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = max(abs(dr), abs(dc)) in (0, 2)
                    set_func(cr + dr, cc + dc, val)

    # Timing patterns
    for i in range(8, n - 8):
        val = (i % 2) == 0
        if not is_func[6][i]:
            set_func(6, i, val)
        if not is_func[i][6]:
            set_func(i, 6, val)

    # Dark module & reserve format coordinates
    set_func(n - 8, 8, True)
    for c in range(9):
        if not is_func[8][c]:
            is_func[8][c] = True
    for r in range(9):
        if not is_func[r][8]:
            is_func[r][8] = True
    for c in range(n - 8, n):
        is_func[8][c] = True
    for r in range(n - 7, n):
        is_func[r][8] = True

    # Version info for v >= 7
    if version >= 7:
        vbits = _bch_version_bits(version)
        for k in range(18):
            bit = bool((vbits >> k) & 1)
            a = k // 3
            b = n - 11 + (k % 3)
            set_func(a, b, bit)
            set_func(b, a, bit)

    return modules, is_func


def _apply_format_bits(modules: list[list[bool]], mask: int) -> None:
    n = len(modules)
    fbits = _bch_format_bits(mask)

    # Copy 1: top-left finder perimeter
    for i in range(6):
        modules[8][i] = bool((fbits >> (14 - i)) & 1)
    modules[8][7] = bool((fbits >> 8) & 1)
    modules[8][8] = bool((fbits >> 7) & 1)
    modules[7][8] = bool((fbits >> 6) & 1)
    for i in range(6):
        modules[5 - i][8] = bool((fbits >> (5 - i)) & 1)

    # Copy 2: bottom-left vertical & top-right horizontal
    for i in range(7):
        modules[n - 1 - i][8] = bool((fbits >> (14 - i)) & 1)
    for i in range(8):
        modules[8][n - 8 + i] = bool((fbits >> (7 - i)) & 1)


def _mask_bit(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty_score(modules: list[list[bool]]) -> int:
    n = len(modules)
    score = 0
    # Rule 1: adjacent runs >= 5
    for r in range(n):
        run = 1
        for c in range(1, n):
            if modules[r][c] == modules[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for c in range(n):
        run = 1
        for r in range(1, n):
            if modules[r][c] == modules[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)

    # Rule 2: 2x2 uniform blocks
    for r in range(n - 1):
        for c in range(n - 1):
            v = modules[r][c]
            if v == modules[r][c + 1] == modules[r + 1][c] == modules[r + 1][c + 1]:
                score += 3

    # Rule 4: dark ratio balance
    dark = sum(1 for row in modules for cell in row if cell)
    pct = (dark * 100) // (n * n)
    prev5 = abs(pct - (pct % 5) - 50) // 5
    next5 = abs(pct + (5 - (pct % 5)) - 50) // 5
    score += min(prev5, next5) * 10
    return score


def encode_qr_matrix(data: str) -> list[list[bool]]:
    """Encode arbitrary UTF-8 string into an ISO/IEC 18004 QR boolean matrix."""
    raw = data.encode("utf-8")
    version = _choose_version(len(raw))
    data_cw = _encode_data_codewords(raw, version)
    stream = _interleave_blocks(data_cw, version)
    all_bits = [(b >> s) & 1 for b in stream for s in range(7, -1, -1)]

    base_modules, is_func = _build_function_grid(version)
    n = len(base_modules)

    # Zigzag placement
    bit_idx = 0
    upward = True
    c = n - 1
    while c > 0:
        if c == 6:
            c -= 1
        rows = range(n - 1, -1, -1) if upward else range(n)
        for r in rows:
            for dc in (0, -1):
                col = c + dc
                if not is_func[r][col]:
                    bit = bool(all_bits[bit_idx]) if bit_idx < len(all_bits) else False
                    base_modules[r][col] = bit
                    bit_idx += 1
        upward = not upward
        c -= 2

    best_mask = 0
    best_penalty = 1 << 30
    best_grid: list[list[bool]] | None = None
    for mask in range(8):
        cand = [row[:] for row in base_modules]
        for r in range(n):
            for col in range(n):
                if not is_func[r][col] and _mask_bit(mask, r, col):
                    cand[r][col] = not cand[r][col]
        _apply_format_bits(cand, mask)
        pen = _penalty_score(cand)
        if pen < best_penalty:
            best_penalty = pen
            best_mask = mask
            best_grid = cand

    assert best_grid is not None
    return best_grid


def generate_qr_svg(data: str, *, scale: int = 6, quiet_zone: int = 4) -> str:
    """Render UTF-8 string as a self-contained crisp SVG QR code."""
    matrix = encode_qr_matrix(data)
    n = len(matrix)
    total = n + quiet_zone * 2
    size_px = total * max(2, int(scale))
    rects = []
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                rects.append(f'<rect x="{c + quiet_zone}" y="{r + quiet_zone}" width="1" height="1"/>')
    title = escape(data)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{size_px}" height="{size_px}" role="img" aria-label="QR: {title}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<g fill="#132822">{"".join(rects)}</g>'
        f"</svg>"
    )
