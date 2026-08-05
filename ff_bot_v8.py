#!/usr/bin/env python3
"""
🔥 Free Fire Bot v8 — مع Debug كامل
   بفك رسالة الخطأ من 400 response
   + بجرب siambhau API للـ guild
"""

import re, sys, json, base64, webbrowser, httpx, asyncio, warnings
warnings.filterwarnings("ignore", message="Unverified HTTPS request")

# ──────────────────── إعدادات ────────────────────
MAIN_KEY = base64.b64decode("WWcmdGMlREV1aDYlWmNeOA==")
MAIN_IV  = base64.b64decode("Nm95WkRyMjJFM3ljaGpNJQ==")
CLIENT_ID     = 100067
CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
RELEASE_VER   = "OB54"

GLOBAL_SERVER = "https://clientbp.ggpolarbear.com"
REGION_SERVERS = {
    "ME": GLOBAL_SERVER, "BD": GLOBAL_SERVER, "PK": GLOBAL_SERVER,
    "SG": GLOBAL_SERVER, "ID": GLOBAL_SERVER, "VN": GLOBAL_SERVER,
    "TH": GLOBAL_SERVER, "TW": GLOBAL_SERVER, "EU": GLOBAL_SERVER,
    "RU": GLOBAL_SERVER, "CIS": GLOBAL_SERVER,
    "IND": "https://clientbp.ind.freefiremobile.com",
    "BR": "https://clientbp.us.freefiremobile.com",
    "US": "https://clientbp.us.freefiremobile.com",
}

# ──────────────────── AES ────────────────────
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding as sym_padding

def aes_encrypt(p: bytes) -> bytes:
    pad = sym_padding.PKCS7(128).padder()
    d = pad.update(p) + pad.finalize()
    c = Cipher(algorithms.AES(MAIN_KEY), modes.CBC(MAIN_IV)).encryptor()
    return c.update(d) + c.finalize()

def aes_decrypt(p: bytes) -> bytes:
    c = Cipher(algorithms.AES(MAIN_KEY), modes.CBC(MAIN_IV)).decryptor()
    d = c.update(p) + c.finalize()
    up = sym_padding.PKCS7(128).unpadder()
    return up.update(d) + up.finalize()

# ──────────────────── Protobuf ────────────────────
def wv(v: int) -> bytes:
    if v == 0: return b'\x00'
    o = bytearray()
    while v > 0:
        b = v & 0x7F; v >>= 7
        if v > 0: b |= 0x80
        o.append(b)
    return bytes(o)

def ef(fi: int, wt: int, d: bytes) -> bytes: return wv((fi << 3) | wt) + d
def es(fi: int, s: str) -> bytes:
    r = s.encode('utf-8'); return ef(fi, 2, wv(len(r)) + r)
def ei(fi: int, v: int) -> bytes: return ef(fi, 0, wv(v))

def dv(data: bytes, o: int) -> tuple[int, int]:
    r = 0; s = 0
    while o < len(data):
        b = data[o]; o += 1; r |= (b & 0x7F) << s; s += 7
        if not (b & 0x80): break
    return r, o

def dpb(data: bytes) -> dict[int, list]:
    fs = {}; i = 0
    while i < len(data):
        try:
            t, i = dv(data, i); fi = t >> 3; wt = t & 7
            if wt == 0: v, i = dv(data, i)
            elif wt == 2:
                l, i = dv(data, i); v = data[i:i+l]; i += l
            else: break
            fs.setdefault(fi, []).append((wt, v))
        except: break
    return fs

def gs(f: dict, n: int, d: str = "") -> str:
    if n in f:
        w, v = f[n][0]
        if w == 2 and isinstance(v, (bytes, bytearray)): return v.decode('utf-8', errors='replace')
    return d

def gi(f: dict, n: int, d: int = 0) -> int:
    if n in f:
        w, v = f[n][0]
        if w == 0: return v
    return d

def dump_pb(data: bytes, prefix: str = "  ") -> str:
    """Dump all protobuf fields as string"""
    if not data: return "(empty)"
    f = dpb(data)
    lines = []
    for fi in sorted(f.keys()):
        for wt, val in f[fi]:
            if wt == 0:
                lines.append(f"{prefix}field {fi} (varint): {val}")
            elif wt == 2:
                if isinstance(val, (bytes, bytearray)):
                    # حاول كـ string
                    try:
                        s = val.decode('utf-8', errors='strict')
                        if s.isprintable() and len(s) > 0:
                            lines.append(f"{prefix}field {fi} (string): \"{s}\"")
                        else: raise ValueError()
                    except:
                        # حاول كـ nested message
                        try:
                            inner = dpb(val)
                            if inner:
                                lines.append(f"{prefix}field {fi} (message):")
                                lines.append(dump_pb(val, prefix + "  "))
                            else:
                                lines.append(f"{prefix}field {fi} (bytes): {val.hex()}")
                        except:
                            lines.append(f"{prefix}field {fi} (bytes): {val.hex()}")
    return "\n".join(lines) if lines else f"(no fields, raw: {data.hex()})"

# ─── Protobuf encoders ───
def encode_login_req(open_id, open_id_type, login_token, platform_type):
    return es(22, open_id) + es(23, str(open_id_type)) + es(29, login_token) + es(77, str(platform_type))

def encode_player_req(account_id):
    return ei(1, account_id) + ei(2, 7)

# ──────────────────── Auto-Detect & JWT ────────────────────
def detect_input(raw: str) -> dict:
    raw = raw.strip()
    m = re.search(r'eat=([A-Za-z0-9_\-]+)', raw)
    if m:
        eat = m.group(1)
        uid_m = re.search(r'account_id=(\d+)', raw)
        region_m = re.search(r'region=([A-Z]+)', raw)
        nick_m = re.search(r'nickname=([^&]+)', raw)
        return {'type': 'eat_url', 'eat': eat,
            'uid': uid_m.group(1) if uid_m else None,
            'region': region_m.group(1) if region_m else 'ME',
            'nickname': nick_m.group(1) if nick_m else None}
    if len(raw.split('.')) == 3 and all(p for p in raw.split('.')):
        return {'type': 'jwt', 'token': raw}
    if re.fullmatch(r'[0-9a-fA-F]{64,}', raw):
        return {'type': 'eat_hex', 'eat': raw, 'region': 'ME'}
    if re.fullmatch(r'\d{5,15}', raw):
        return {'type': 'uid', 'uid': raw, 'region': 'ME'}
    return {'type': 'unknown', 'raw': raw}

def decode_jwt(token: str) -> dict | None:
    try:
        parts = token.split('.')
        if len(parts) != 3: return None
        b = parts[1]; p = 4 - len(b) % 4
        if p != 4: b += '=' * p
        return json.loads(base64.urlsafe_b64decode(b))
    except: return None

# ──────────────────── EAT → JWT ────────────────────
async def eat_to_jwt(eat: str) -> tuple[str, str, str]:
    t = httpx.Timeout(20.0, connect=10.0)
    jwt = ""; at = ""; oi = ""

    print("   🔑 [1/3] M41NUL EAT→JWT...")
    try:
        async with httpx.AsyncClient(timeout=t) as c:
            r = await c.get("https://ff-eat-to-jwt-bio-update-m41nul.vercel.app/api/verify-token", params={"eat_token": eat})
            if r.status_code == 200:
                d = r.json(); jwt = d.get("jwt_token", "")
                if jwt:
                    print("   ✅ واخد JWT!")
                    dec = decode_jwt(jwt)
                    if dec: oi = dec.get('external_id', '') or dec.get('open_id', '')
    except Exception as e: print(f"   ⚠️ {e}")

    print("   🔑 [2/3] M41NUL EAT→Access Token...")
    try:
        async with httpx.AsyncClient(timeout=t) as c:
            r = await c.get("https://ff-eat-token-to-access-token.vercel.app/Eat", params={"eat_token": eat})
            if r.status_code == 200:
                d = r.json(); at = d.get("access_token", ""); oi2 = d.get("open_id", "")
                if at:
                    print("   ✅ واخد Access Token!")
                    if not oi and oi2: oi = oi2
                    elif not oi:
                        dec = decode_jwt(at)
                        if dec: oi = dec.get("open_id", "")
    except Exception as e: print(f"   ⚠️ {e}")

    if not jwt:
        print("   🔑 [3/3] KillerSharmaBot...")
        try:
            async with httpx.AsyncClient(timeout=t, verify=False) as c:
                r = await c.get("https://access.killersharmabot.online/access", params={"access_token": eat})
                if r.status_code == 200:
                    d = r.json(); jwt = d.get("token", ""); at2 = d.get("access_token", "")
                    if jwt: print("   ✅ واخد JWT!")
                    elif at2: at = at2; print("   ✅ واخد Access Token!")
        except Exception as e: print(f"   ⚠️ {e}")

    return jwt, at, oi

# ──────────────────── MajorLogin ────────────────────
async def major_login(access_token, open_id, open_id_type=8, platform_type=4):
    print("   🎮 MajorLogin...")
    enc = aes_encrypt(encode_login_req(open_id, open_id_type, access_token, platform_type))
    hdrs = {
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 15; I2404 Build/AP3A.240905.015.A2_V000L1)",
        "Connection": "Keep-Alive", "Accept-Encoding": "gzip",
        "Content-Type": "application/octet-stream", "Expect": "100-continue",
        "X-Unity-Version": "2018.4.11f1", "X-GA": "v1 1", "ReleaseVersion": RELEASE_VER,
    }
    for url in ["https://loginbp.ggpolarbear.com/MajorLogin", "https://loginbp.ggwhitehawk.com/MajorLogin"]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as c:
                r = await c.post(url, content=enc, headers=hdrs)
                if r.status_code == 200:
                    dec = aes_decrypt(r.content); f = dpb(dec)
                    jwt = gs(f, 1); surl = gs(f, 3)
                    if jwt: print(f"   ✅ MajorLogin شغال!"); return jwt, surl
        except: pass
    return "", ""

# ──────────────────── Game Server Call ────────────────────
def gh(jwt: str, ct: str = "application/x-www-form-urlencoded") -> dict:
    return {
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 15; I2404 Build/AP3A.240905.015.A2_V000L1)",
        "Connection": "Keep-Alive", "Accept-Encoding": "gzip",
        "Authorization": f"Bearer {jwt}", "X-Unity-Version": "2018.4.11f1",
        "X-GA": "v1 1", "ReleaseVersion": RELEASE_VER,
        "Content-Type": ct,
    }

async def gcall_debug(surl, ep, jwt, pb, ct="application/x-www-form-urlencoded", encrypt=True) -> tuple[int, bytes | None, bytes]:
    """إرسال طلب → (status, decrypted_data, raw_response)"""
    try:
        content = aes_encrypt(pb) if encrypt else pb
        async with httpx.AsyncClient(timeout=15.0) as c:
            r = await c.post(f"{surl}/{ep}", content=content, headers=gh(jwt, ct))
            raw = r.content
            if r.status_code == 200:
                try: return 200, aes_decrypt(raw), raw
                except: return 200, raw, raw
            return r.status_code, None, raw
    except Exception as e:
        return -1, None, b''

# ──────────────────── Player Info ────────────────────
async def get_player_info(surl, jwt, uid):
    print("\n👤 بجيب معلومات الحساب...")
    status, resp, _ = await gcall_debug(surl, "GetPlayerPersonalShow", jwt, encode_player_req(uid))
    if status == 200 and resp:
        f = dpb(resp)
        info = {'nickname': '', 'level': 0, 'region': '', 'clan_name': '', 'clan_id': 0, 'rank': 0, 'liked': 0}
        if 1 in f:
            wt, val = f[1][0]
            if wt == 2 and isinstance(val, (bytes, bytearray)):
                bi = dpb(val)
                info['nickname']  = gs(bi, 3)
                info['region']    = gs(bi, 5)
                info['level']     = gi(bi, 6)
                info['clan_name'] = gs(bi, 13)
                info['rank']      = gi(bi, 14)
                info['liked']     = gi(bi, 21)
                info['clan_id']   = gi(bi, 54)
        if 6 in f:
            wt, val = f[6][0]
            if wt == 2 and isinstance(val, (bytes, bytearray)):
                ci = dpb(val)
                if not info['clan_name']: info['clan_name'] = gs(ci, 2)
                if not info['clan_id']: info['clan_id'] = gi(ci, 1)
        print(f"   🏷️ Name: {info['nickname'] or '?'}")
        print(f"   📊 Level: {info['level']} | 🏆 Rank: {info['rank']} | ❤️ Liked: {info['liked']}")
        print(f"   🌍 Region: {info['region']}")
        if info['clan_name']:
            print(f"   🏠 Clan: {info['clan_name']} (ID: {info['clan_id']})")
        else:
            print(f"   🏠 مش في تيم")
        return info
    print(f"   ⚠️ HTTP {status}")
    return None

# ──────────────────── Debug RequestJoinClan ────────────────────
async def debug_join_clan(jwt, clan_id, surl):
    """
    ببعت RequestJoinClan وبفك رسالة الخطأ بالكامل
    """
    print(f"\n🔍═══ DEBUG RequestJoinClan (Clan ID: {clan_id}) ═══")

    # ═══ التجربة 1: RequestJoinClan بـ field 1 ═══
    pb = ei(1, clan_id)
    for ct in ["application/x-www-form-urlencoded", "application/octet-stream"]:
        ct_name = "form" if "form" in ct else "octet"
        print(f"\n   📡 Content-Type: {ct_name}")

        # مشفرة بـ AES
        status, dec, raw = await gcall_debug(surl, "RequestJoinClan", jwt, pb, ct, encrypt=True)
        print(f"   🔐 مشفرة: HTTP {status}")
        if raw:
            print(f"      Raw ({len(raw)} bytes): {raw.hex()}")
            # حاول أفك بـ AES
            try:
                d = aes_decrypt(raw)
                print(f"      AES decrypted ({len(d)} bytes): {d.hex()}")
                print(f"      Protobuf:")
                print(dump_pb(d, "         "))
            except Exception as e:
                print(f"      AES فشل: {e}")
            # حاول كـ protobuf مباشرة (من غير AES)
            print(f"      بدون AES:")
            print(dump_pb(raw, "         "))

        # من غير تشفير
        status2, dec2, raw2 = await gcall_debug(surl, "RequestJoinClan", jwt, pb, ct, encrypt=False)
        print(f"   🔓 غير مشفرة: HTTP {status2}")
        if raw2:
            print(f"      Raw ({len(raw2)} bytes): {raw2.hex()}")
            print(f"      Protobuf:")
            print(dump_pb(raw2, "         "))

    # ═══ التجربة 2: بجرب MajorLogin JWT لو مختلف ═══
    # بجرب كمان بـ field numbers أكتر
    print(f"\n   📡 بجرب field numbers عالية...")
    for fnum in [10, 20, 30, 40, 50, 100]:
        pb2 = ei(fnum, clan_id)
        status, _, raw = await gcall_debug(surl, "RequestJoinClan", jwt, pb2)
        if status != 400:
            print(f"      field {fnum}: HTTP {status} ← مختلف!")
            if raw:
                try:
                    d = aes_decrypt(raw)
                    print(dump_pb(d, "         "))
                except: pass
        # بس لو 400، بص في الـ response
        elif raw:
            try:
                d = aes_decrypt(raw)
                f = dpb(d)
                err_code = gi(f, 1, -1)
                err_msg = gs(f, 2)
                if err_code != 0 or err_msg:
                    print(f"      field {fnum}: err_code={err_code} err_msg={err_msg}")
            except: pass

    # ═══ التجربة 3: siambhau API ═══
    print(f"\n   📡 بجرب siambhau FreeFireApi...")
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            # بجرب من غير API key
            r = await c.get(f"http://siambhau69.eu.cc/guild/join", params={"clan_id": str(clan_id), "jwt": jwt})
            print(f"      HTTP {r.status_code}: {r.text[:200]}")
    except Exception as e:
        print(f"      فشل: {e}")

    # ═══ التجربة 4: M41NUL APIs ═══
    print(f"\n   📡 بجرب M41NUL APIs...")
    for endpoint in ["join-clan", "guild-join", "clan-join"]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as c:
                r = await c.get(f"https://ff-eat-to-jwt-bio-update-m41nul.vercel.app/api/{endpoint}",
                    params={"jwt_token": jwt, "clan_id": str(clan_id)})
                if r.status_code != 404:
                    print(f"      /{endpoint}: HTTP {r.status_code} ← موجود!")
                    print(f"      {r.text[:200]}")
                else:
                    print(f"      /{endpoint}: 404")
        except: pass

    print(f"\n   ═══ انتهى الـ Debug ═══")

# ──────────────────── Join Clan ────────────────────
async def join_clan(jwt, clan_id, surl):
    # الأول اعمل debug عشان نفهم المشكلة
    await debug_join_clan(jwt, clan_id, surl)

# ──────────────────── Leave Clan ────────────────────
async def leave_clan(jwt, surl):
    print(f"\n🚪 بطلع من التيام...")
    for ep in ["LeaveClan", "QuitClan"]:
        for pb in [ei(1, 0), b'']:
            status, resp, raw = await gcall_debug(surl, ep, jwt, pb)
            if status == 200 and resp:
                f = dpb(resp)
                if gi(f, 1, -1) == 0:
                    print(f"   ✅ طلعت!"); return True
            elif status == 400 and raw:
                print(f"   📋 {ep}: 400")
                try:
                    d = aes_decrypt(raw)
                    print(dump_pb(d, "      "))
                except: pass
    print(f"   ❌ فشل"); return False

# ──────────────────── Redeem Code ────────────────────
async def redeem_code(jwt, code, surl):
    print(f"\n🎁 بجرب الكود: {code}...")
    for ep in ["RedeemCode", "UseGiftCode"]:
        status, resp, _ = await gcall_debug(surl, ep, jwt, es(1, code))
        if status == 200 and resp:
            f = dpb(resp)
            if gi(f, 1, -1) == 0: print(f"   ✅!"); return True
    url = "https://reward.ff.garena.com/en"
    try: webbrowser.open(url)
    except: pass
    print(f"   💡 افتح {url} وحط الكود: {code}")
    return False

# ──────────────────── Login ────────────────────
async def do_login(eat, uid=None, region="ME", nickname=None):
    print(f"🔄 بعمل تسجيل دخول...")
    if uid: print(f"   👤 UID: {uid}")
    print(f"   🌍 Region: {region}")
    jwt, at, oi = await eat_to_jwt(eat)
    if not jwt: print(f"\n❌ فشل!"); return "", "", "", ""
    dec = decode_jwt(jwt) or {}
    account_id = str(dec.get('account_id', uid or ''))
    ext_id = dec.get('external_id', '') or dec.get('open_id', '')
    ext_type = dec.get('external_type', 8)
    surl = ""
    if at and (oi or ext_id):
        print(f"\n🔄 MajorLogin...")
        ml_jwt, surl = await major_login(at, oi or ext_id, open_id_type=ext_type)
        if ml_jwt and not jwt: jwt = ml_jwt
    if not surl:
        surl = REGION_SERVERS.get(region, GLOBAL_SERVER)
        print(f"   🖥️ Server: {surl}")
    return jwt, surl, account_id, region

# ──────────────────── القائمة ────────────────────
async def menu(jwt, surl, uid, region):
    print(f"\n{'='*55}\n✅ تم تسجيل الدخول!\n{'='*55}")
    print(f"   👤 UID: {uid} | 🌍 {region} | 🖥️ {surl}")
    if surl and uid:
        try: await get_player_info(surl, jwt, int(uid))
        except: pass
    while True:
        print(f"\n{'='*55}\n📋 إيه اللي عايز تعمله؟\n{'='*55}")
        print("  1️⃣  دخول تيم (Clan ID) — مع debug")
        print("  2️⃣  طلع من التيام")
        print("  3️⃣  كود هدية")
        print("  4️⃣  معلومات الحساب")
        print("  0️⃣  خروج\n")
        ch = input("👉 اختار: ").strip()
        if ch == "1":
            cid = input("🏆 Clan ID: ").strip()
            if cid.isdigit(): await join_clan(jwt, int(cid), surl)
        elif ch == "2": await leave_clan(jwt, surl)
        elif ch == "3":
            code = input("🎁 الكود: ").strip().upper()
            if code: await redeem_code(jwt, code, surl)
        elif ch == "4":
            if surl and uid: await get_player_info(surl, jwt, int(uid))
        elif ch == "0": print("\n👋 باي!"); break
        else: print("   ❌ اختيار مش صح")

# ──────────────────── Main ────────────────────
async def main():
    print(f"{'='*55}\n🔥 Free Fire Bot v8 (Debug)\n{'='*55}")
    raw = input("\n📎 حط الرابط أو الـ EAT Token:\n> ").strip()
    if not raw: print("❌ مفيش!"); return
    info = detect_input(raw)
    print(f"\n🔍 اكتشف: {info['type']}")
    jwt = ""; surl = ""; uid = ""; region = "ME"
    if info['type'] == 'eat_url':
        jwt, surl, uid, region = await do_login(info['eat'], info.get('uid'), info.get('region', 'ME'), info.get('nickname'))
    elif info['type'] == 'eat_hex':
        jwt, surl, uid, region = await do_login(info['eat'], None, info.get('region', 'ME'))
    elif info['type'] == 'jwt':
        d = decode_jwt(info['token']) or {}
        jwt = info['token']; uid = str(d.get('account_id', ''))
        region = d.get('noti_region', d.get('lock_region', 'ME'))
        surl = REGION_SERVERS.get(region, GLOBAL_SERVER)
    elif info['type'] == 'uid':
        eat = input(f"🔑 EAT Token لـ UID {info['uid']}: ").strip()
        if eat: jwt, surl, uid, region = await do_login(eat, info['uid'], info.get('region', 'ME'))
    else: print("❌ مش قادر أتعرف!"); return
    if not jwt: print("\n❌ فشل تسجيل الدخول!"); return
    await menu(jwt, surl, uid, region)

if __name__ == "__main__":
    asyncio.run(main())
