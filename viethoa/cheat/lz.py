"""LZString (dạng base64) mà RPG Maker MV dùng để nén file save."""
KEY = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="


def decompress(text):
    data = [KEY.index(c) for c in text.strip() if c != "="]
    bits = (d >> (5 - i) & 1 for d in data for i in range(6))

    def take(n):
        v = 0
        for i in range(n):
            b = next(bits, None)
            if b is None:
                raise ValueError("lz")               # hết dữ liệu mà chưa thấy dấu kết thúc
            v |= b << i
        return v

    out, words, width, grow = [], {}, 3, 4
    kind = take(2)
    if kind == 2:
        return ""
    w = chr(take(16 if kind else 8))
    words[3], size = w, 4
    out.append(w)
    while True:
        c = take(width)
        if c == 2:
            return "".join(out)
        if c < 2:
            words[size] = chr(take(16 if c else 8))
            c = size
            size += 1
            grow -= 1
            if not grow:
                grow, width = 1 << width, width + 1
        if c in words:
            e = words[c]
        elif c == size:
            e = w + w[0]
        else:
            raise ValueError("lz")
        out.append(e)
        words[size] = w + e[0]
        size += 1
        grow -= 1
        w = e
        if not grow:
            grow, width = 1 << width, width + 1


def compress(text):
    bits, words, fresh, width, grow, size, w = [], {}, set(), 2, 2, 3, ""

    def put(v, n):
        bits.extend(v >> i & 1 for i in range(n))

    def flush():
        nonlocal width, grow
        if w in fresh:
            o = ord(w)
            put(1 if o > 255 else 0, width)
            put(o, 16 if o > 255 else 8)
            grow -= 1
            if not grow:
                grow, width = 1 << width, width + 1
            fresh.discard(w)
        else:
            put(words[w], width)
        grow -= 1
        if not grow:
            grow, width = 1 << width, width + 1

    for c in text:
        if c not in words:
            words[c] = size
            size += 1
            fresh.add(c)
        if w + c in words:
            w += c
        else:
            flush()
            words[w + c] = size
            size += 1
            w = c
    if w:
        flush()
    put(2, width)
    bits.append(0)
    bits += [0] * (-len(bits) % 6)
    out = "".join(KEY[int("".join(map(str, bits[i:i + 6])), 2)] for i in range(0, len(bits), 6))
    return out + "=" * (-len(out) % 4)
