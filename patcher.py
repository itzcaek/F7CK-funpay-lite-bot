#!/usr/bin/env python3
"""
FunPay Lite Bot Patcher (поддерживаемые версии: 2.0.6, 2.0.7, 2.3.4, 2.3.5, 2.4.3)
Автоматически скачивает, распаковывает и патчит расширение.

Использование:
    python patcher.py
    python patcher.py original.crx --output funpay-lite-bot-patched

Результат:
    папка funpay-lite-bot-patched/ — готова к загрузке в Chrome
"""

import argparse
import io
import os
import re
import sys
import json
import struct
import shutil
import urllib.request
import zipfile
import tempfile
from pathlib import Path

# ─── Настройки ───────────────────────────────────────────────
EXTENSION_ID = "amicfiagmpbgfiiopieeemlkblfeeeip"
CRX_URL = (
    f"https://clients2.google.com/service/update2/crx?"
    f"response=redirect&prodversion=128.0&acceptformat=crx2,crx3"
    f"&x=id%3D{EXTENSION_ID}%26uc"
)
OUTPUT_DIR = "funpay-lite-bot-patched"

# Поддерживаемые версии расширения. Патч помечается версией прямо в описании:
#   "… v2.3.4 …"        — только 2.3.4
#   "… v2.3.4/v2.3.5 …" — обе версии
#   "… v2.0.x …"        — все версии этой линейки (2.0.6, 2.0.7)
#   без "v…"            — универсальный, применяется всегда
SUPPORTED_VERSIONS = ("2.0.6", "2.0.7", "2.3.4", "2.3.5", "2.4.3")
LATEST_VERSION = SUPPORTED_VERSIONS[-1]


class PatchError(ValueError):
    """Входной пакет нельзя полностью и безопасно пропатчить."""

# ─── Цвета для терминала ─────────────────────────────────────
class C:
    OK = "\033[92m"
    WARN = "\033[93m"
    ERR = "\033[91m"
    BOLD = "\033[1m"
    END = "\033[0m"

def ok(msg):   print(f"{C.OK}[OK]{C.END} {msg}")
def warn(msg): print(f"{C.WARN}[!]{C.END} {msg}")
def err(msg):  print(f"{C.ERR}[X]{C.END} {msg}")
def header(msg): print(f"\n{C.BOLD}{'─'*50}\n  {msg}\n{'─'*50}{C.END}")


# ─── Скачивание CRX ──────────────────────────────────────────
def download_crx():
    header("Скачивание расширения из Chrome Web Store")
    print(f"  URL: {CRX_URL[:60]}...")
    try:
        req = urllib.request.Request(CRX_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        ok(f"Скачано {len(data):,} байт")
        return data
    except Exception as e:
        raise PatchError(f"Ошибка скачивания: {e}") from e


# ─── Извлечение CRX → ZIP → папка ────────────────────────────
def get_zip_data(data: bytes) -> bytes:
    """Отделяет ZIP от заголовка CRX2/CRX3, проверяя длины."""
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return data
    if data[:4] != b"Cr24" or len(data) < 12:
        raise PatchError("Неизвестный или повреждённый формат. Нужен CRX или ZIP.")

    version = struct.unpack_from("<I", data, 4)[0]
    if version == 2:
        if len(data) < 16:
            raise PatchError("Повреждён заголовок CRX2.")
        public_key_size, signature_size = struct.unpack_from("<II", data, 8)
        offset = 16 + public_key_size + signature_size
    elif version == 3:
        offset = 12 + struct.unpack_from("<I", data, 8)[0]
    else:
        raise PatchError(f"Неподдерживаемый формат CRX{version}.")

    if data[offset:offset + 4] not in (b"PK\x03\x04", b"PK\x05\x06"):
        raise PatchError("Повреждённый CRX: ZIP не найден после заголовка.")
    return data[offset:]


def extract_crx(crx_data: bytes, output_path: str):
    header("Распаковка CRX / ZIP")
    root = Path(output_path).resolve()
    with zipfile.ZipFile(io.BytesIO(get_zip_data(crx_data))) as archive:
        for member in archive.infolist():
            name = member.filename.replace("\\", "/")
            target = (root / name).resolve()
            if (not target.is_relative_to(root) or ":" in name
                    or ".." in name.split("/")
                    or member.external_attr >> 16 & 0o170000 == 0o120000):
                raise PatchError(f"Недопустимый путь в архиве: {member.filename}")
        archive.extractall(root)
    ok(f"Распаковано в {output_path}/")


# ─── Патчи ────────────────────────────────────────────────────

CONTENT_SIMPLE_PATCHES = [
    # v2.0.6 toggle
    (
        "Hide colors v2.0.6 → no login required",
        'async function b(){if(l.checked){if(!e){l.checked=!1,W();return}if(!A(e,Nm)){l.checked=!1,z({title:u("featureGatedCommunityTitle"),message:u("nicknameColorHideNeedCommunity"),tier:"community"});return}await D(Vt,!0),r(!0),e.nicknameColor&&lr()}else await D(Vt,!1),r(!1)}',
        'async function b(){if(l.checked){await D(Vt,!0),r(!0),e&&e.nicknameColor&&lr()}else await D(Vt,!1),r(!1)}'
    ),
    # v2.0.7 toggle
    (
        "Hide colors v2.0.7 → no login required",
        'async function b(){if(l.checked){if(!e){l.checked=!1,W();return}if(!A(e,Om)){l.checked=!1,z({title:u("featureGatedCommunityTitle"),message:u("nicknameColorHideNeedCommunity"),tier:"community"});return}await D(Ft,!0),r(!0),e.nicknameColor&&ur()}else await D(Ft,!1),r(!1)}',
        'async function b(){if(l.checked){await D(Ft,!0),r(!0),e&&e.nicknameColor&&ur()}else await D(Ft,!1),r(!1)}'
    ),
    # v2.3.4 toggle: hide nickname styles without account/community gate
    (
        "Hide colors v2.3.4 → no login required",
        'if(y){if(!e){m.checked=!1,nt();return}if(!D(e,dC)){m.checked=!1,Ne({feature:"nickname_color",title:p("featureGatedCommunityTitle"),message:p("nicknameColorHideNeedCommunity"),tier:"community"});return}}if(!e){Y(Mi,!1),l(!1,null);return}',
        'if(!e){Y(Mi,y),l(y,null);return}'
    ),
    # v2.3.5 toggle: hide nickname styles (имена функций переименованы)
    (
        "Hide colors v2.3.5 → no login required",
        'if(y){if(!e){m.checked=!1,nt();return}if(!D(e,EC)){m.checked=!1,Ne({feature:"nickname_color",title:p("featureGatedCommunityTitle"),message:p("nicknameColorHideNeedCommunity"),tier:"community"});return}}if(!e){Y(Bi,!1),l(!1,null);return}',
        'if(!e){Y(Bi,y),l(y,null);return}'
    ),
    # Nickname style save: снимаем требование аккаунта расширения
    (
        "Nickname style save v2.3.4/v2.3.5 → no account required",
        'let ae=()=>{m=!1,j()},ye=await q().catch(()=>null);if(!ye)return ae(),ee&&nt(),{ok:!1,code:"NO_AUTH"};',
        'let ae=()=>{m=!1,j()},ye=await q().catch(()=>null);'
    ),
    # Legacy reset helpers (v2.0.6/v2.0.7)
    (
        "lr() v2.0.6 — reset nickname color → no-fail",
        'function lr(){chrome.runtime.sendMessage({target:"background",method:"setNicknameColor",payload:{styleKey:null}}).catch(()=>{})}',
        'function lr(){try{localStorage.removeItem("LBNicknameColor")}catch{}chrome.runtime.sendMessage({target:"background",method:"setNicknameColor",payload:{styleKey:null}}).catch(()=>{})}'
    ),
    (
        "ur() v2.0.7 — reset nickname color → no-fail",
        'function ur(){chrome.runtime.sendMessage({target:"background",method:"setNicknameColor",payload:{styleKey:null}}).catch(()=>{})}',
        'function ur(){try{localStorage.removeItem("LBNicknameColor")}catch{}chrome.runtime.sendMessage({target:"background",method:"setNicknameColor",payload:{styleKey:null}}).catch(()=>{})}'
    ),
    # v2.4.3
    (
        'Hide colors v2.4.3 — no login required',
        'if(h){if(!e){m.checked=!1,Xe();return}if(!ne(e,bN)){m.checked=!1,Je({feature:"nickname_color",title:f("featureGatedCommunityTitle"),message:f("nicknameColorHideNeedCommunity"),tier:"community"});return}}if(!e){oe(km,!1),l(!1,null);return}',
        'if(!e){oe(km,h),l(h,null);return}'
    ),
    (
        'Nickname style save v2.4.3 — no account required',
        'let I=()=>{h=!1,T()},X=await Z().catch(()=>null);if(!X)return I(),j&&Xe(),{ok:!1,code:"NO_AUTH"};',
        'let I=()=>{h=!1,T()},X=await Z().catch(()=>null);'
    ),
]

CONTENT_FUNCTION_PATCHES = [
    # (описание, начало функции, обязательный маркер внутри старой функции, замена)
    ("ua() v2.0.6 — Community check → always true", "function ua(", 'planKey==="community"', 'function ua(e){return true}'),
    ("pa() v2.0.7 — Community check → always true", "function pa(", 'planKey==="community"', 'function pa(e){return true}'),
    ("uu() v2.3.4 — Community check → always true", "function uu(", 'planKey==="community"', 'function uu(e){return true}'),
    ("hd() v2.3.5 — Community check → always true", "function hd(", 'planKey==="community"', 'function hd(e){return true}'),

    ("yu() v2.0.6 — Pro check → always true", "function yu(", 'planKey==="pro"', 'function yu(){return true}'),
    ("wu() v2.0.7 — Pro check → always true", "function wu(", 'planKey==="pro"', 'function wu(){return true}'),

    ("Fr() v2.0.6 — Tier display → always Pro", "function Fr(", 'tier:"basic"', 'function Fr(e){return{tier:"pro",label:we("pro")}}'),
    ("Ur() v2.0.7 — Tier display → always Pro", "function Ur(", 'tier:"basic"', 'function Ur(e){return{tier:"pro",label:we("pro")}}'),
    ("qE() v2.3.4 — Best subscription → always Premium", "function qE(", "filter(at)", 'function qE(e){return{planKey:"premium",status:"active",expiresAt:null}}'),
    ("zE() v2.3.5 — Best subscription → always Premium", "function zE(", "filter(at)", 'function zE(e){return{planKey:"premium",status:"active",expiresAt:null}}'),

    ("A() v2.0.x — Feature gate → always true", "function A(", ".includes(t)", 'function A(e,t){return true}'),
    ("D() v2.3.4/v2.3.5 — Feature gate → always true", "function D(", ".includes(t)", 'function D(e,t){return true}'),
    # v2.4.3
    (
        'Kb() v2.4.3 — Community check → always true',
        'function Kb(',
        'planKey==="community"',
        'function Kb(e){return true}'
    ),
    (
        'WR() v2.4.3 — Best subscription → always Premium',
        'function WR(',
        'filter(nt)',
        'function WR(e){return{planKey:"premium",status:"active",expiresAt:null}}'
    ),
    (
        'L1() v2.4.3 — Tier display → Premium',
        'function L1(',
        'tier:"basic"',
        'function L1(e){return{tier:"premium",label:vn("premium")}}'
    ),
    (
        'ne() v2.4.3 — Feature gate → always true',
        'function ne(',
        '.includes(t)',
        'function ne(e,t){return true}'
    ),
    (
        'Fy() v2.4.3 — hide cached partner cards',
        'function Fy(',
        'oM()',
        'function Fy(){let e=Ny();e&&iM(e)}'
    ),
    (
        'Md() v2.4.3 — hide partner section and satellite',
        'async function Md(',
        'Partners: render failed',
        'async function Md(){let e=Ny();e&&iM(e)}'
    ),
    # v2.4.3 telemetry bridges
    (
        'Yo() v2.4.3 lite-stat tracking blocked',
        'function Yo(',
        'trackLiteStat',
        'function Yo(e,t){}'
    ),
    (
        '$t() v2.4.3 funnel event bridge blocked',
        'function $t(',
        'trackFunnelEvent',
        'function $t(e,t){}'
    ),

]

BACKGROUND_FUNCTION_PATCHES = [
    # v2.3.4 orders export: async mr() отвечает за /orders/export
    (
        "mr() v2.3.4 — orders export → client-side",
        "async function mr(",
        "/orders/export",
        'async function mr(e,n,r,t,o,a,s){let orders=o.map(h=>_i(h,s?.get(h.orderId)??null));let count=orders.length;let fname="funpaylitebot-"+e+"-export."+n;if(n==="json"){let json=JSON.stringify(orders,null,2);let bytes=new TextEncoder().encode(json);return{ok:!0,file:{base64:Ni(bytes),filename:fname,mime:"application/json",count:count}}}let header=["orderId","description","subcategory","price","currency","counterUsername","counterId","status","orderDateMs","orderDateText","costPrice","costCurrency"];let csvRows=[header.join(",")];for(let ord of orders){let row=header.map(h=>{let v=ord[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);return{ok:!0,file:{base64:Ni(allBytes),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    # v2.3.5 orders export: pr() (маппер переименован _i → Li)
    (
        "pr() v2.3.5 — orders export → client-side",
        "async function pr(",
        "/orders/export",
        'async function pr(e,n,r,t,o,a,s){let orders=o.map(h=>Li(h,s?.get(h.orderId)??null));let count=orders.length;let fname="funpaylitebot-"+e+"-export."+n;if(n==="json"){let json=JSON.stringify(orders,null,2);let bytes=new TextEncoder().encode(json);return{ok:!0,file:{base64:Fi(bytes),filename:fname,mime:"application/json",count:count}}}let header=["orderId","description","subcategory","price","currency","counterUsername","counterId","status","orderDateMs","orderDateText","costPrice","costCurrency"];let csvRows=[header.join(",")];for(let ord of orders){let row=header.map(h=>{let v=ord[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);return{ok:!0,file:{base64:Fi(allBytes),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    # v2.0.x orders export: pt()
    (
        "pt() v2.0.x — orders export → client-side",
        "function pt(",
        "/orders/export",
        'function pt(e,r,t,n,o,s,a){let orders=o.map(g=>Ro(g,a?.get(g.orderId)??null));let count=orders.length;let fname="funpaylitebot-"+e+"-export."+r;if(r==="json"){let json=JSON.stringify(orders,null,2);let bytes=new TextEncoder().encode(json);let b64="";for(let i=0;i<bytes.length;i+=32768)b64+=String.fromCharCode.apply(null,Array.from(bytes.subarray(i,i+32768)));return{ok:!0,file:{base64:btoa(b64),filename:fname,mime:"application/json",count:count}}}let header=["orderId","description","subcategory","price","currency","counterUsername","counterId","status","orderDateMs","orderDateText","costPrice","costCurrency"];let csvRows=[header.join(",")];for(let ord of orders){let row=header.map(h=>{let v=ord[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);let b64="";for(let i=0;i<allBytes.length;i+=32768)b64+=String.fromCharCode.apply(null,Array.from(allBytes.subarray(i,i+32768)));return{ok:!0,file:{base64:btoa(b64),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    # v2.3.4 finances export: async lr() отвечает за /finances/export
    (
        "lr() v2.3.4 — finances export → client-side",
        "async function lr(",
        "/finances/export",
        'async function lr(e,n,r,t,o){let txs=t.map(Oi);let count=txs.length;let fname="funpaylitebot-finances-export."+e;if(e==="json"){let json=JSON.stringify(txs,null,2);let bytes=new TextEncoder().encode(json);return{ok:!0,file:{base64:Ui(bytes),filename:fname,mime:"application/json",count:count}}}let header=["id","dateMs","txType","status","title","signed","currency","refOrderId"];let csvRows=[header.join(",")];for(let tx of txs){let row=header.map(h=>{let v=tx[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);return{ok:!0,file:{base64:Ui(allBytes),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    # v2.3.5 finances export: ur() (маппер переименован Oi → Ii)
    (
        "ur() v2.3.5 — finances export → client-side",
        "async function ur(",
        "/finances/export",
        'async function ur(e,n,r,t,o){let txs=t.map(Ii);let count=txs.length;let fname="funpaylitebot-finances-export."+e;if(e==="json"){let json=JSON.stringify(txs,null,2);let bytes=new TextEncoder().encode(json);return{ok:!0,file:{base64:_i(bytes),filename:fname,mime:"application/json",count:count}}}let header=["id","dateMs","txType","status","title","signed","currency","refOrderId"];let csvRows=[header.join(",")];for(let tx of txs){let row=header.map(h=>{let v=tx[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);return{ok:!0,file:{base64:_i(allBytes),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    # v2.0.x finances export: lt()
    (
        "lt() v2.0.x — finances export → client-side",
        "async function lt(",
        "/finances/export",
        'async function lt(e,r,t,n,o){let txs=n.map(Po);let count=txs.length;let fname="funpaylitebot-finances-export."+e;if(e==="json"){let json=JSON.stringify(txs,null,2);let bytes=new TextEncoder().encode(json);let b64="";for(let i=0;i<bytes.length;i+=32768)b64+=String.fromCharCode.apply(null,Array.from(bytes.subarray(i,i+32768)));return{ok:!0,file:{base64:btoa(b64),filename:fname,mime:"application/json",count:count}}}let header=["id","dateMs","txType","status","title","signed","currency","refOrderId"];let csvRows=[header.join(",")];for(let tx of txs){let row=header.map(h=>{let v=tx[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);let b64="";for(let i=0;i<allBytes.length;i+=32768)b64+=String.fromCharCode.apply(null,Array.from(allBytes.subarray(i,i+32768)));return{ok:!0,file:{base64:btoa(b64),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    # Unconfirmed orders filter: v2.3.4 = vo(), v2.0.x = Ir()
    (
        "vo() v2.3.4 — unconfirmed filter → client-side",
        "async function vo(",
        "/orders/unconfirmed/filter",
        'async function vo(e,r){let t=[];try{await e.db.iterateByDate(null,null,o=>{o.orderStatus==="paid"&&t.push({orderId:o.orderId,orderDate:o.orderDate})})}catch(o){return S(`listUnconfirmedOrders: IDB iterate failed: ${o.message}`),{ok:!1,code:"IDB_ERROR",message:o.message}}if(t.length===0)return{ok:!0,results:r.thresholdsHours.map(o=>({thresholdHours:o,ids:[]}))};let now=Date.now();let results=r.thresholdsHours.map(h=>{let cutoff=now-h*3600000;let ids=t.filter(o=>o.orderDate<=cutoff).map(o=>o.orderId);return{thresholdHours:h,ids:ids}});return{ok:!0,results:results}}'
    ),
    # v2.3.5 unconfirmed filter: Oo()
    (
        "Oo() v2.3.5 — unconfirmed filter → client-side",
        "async function Oo(",
        "/orders/unconfirmed/filter",
        'async function Oo(e,r){let t=[];try{await e.db.iterateByDate(null,null,o=>{o.orderStatus==="paid"&&t.push({orderId:o.orderId,orderDate:o.orderDate})})}catch(o){return S(`listUnconfirmedOrders: IDB iterate failed: ${o.message}`),{ok:!1,code:"IDB_ERROR",message:o.message}}if(t.length===0)return{ok:!0,results:r.thresholdsHours.map(o=>({thresholdHours:o,ids:[]}))};let now=Date.now();let results=r.thresholdsHours.map(h=>{let cutoff=now-h*3600000;let ids=t.filter(o=>o.orderDate<=cutoff).map(o=>o.orderId);return{thresholdHours:h,ids:ids}});return{ok:!0,results:results}}'
    ),
    (
        "Ir() v2.0.x — unconfirmed filter → client-side",
        "async function Ir(",
        "/orders/unconfirmed/filter",
        'async function Ir(e,r){let t=[];try{await e.db.iterateByDate(null,null,o=>{o.orderStatus==="paid"&&t.push({orderId:o.orderId,orderDate:o.orderDate})})}catch(o){return k(`listUnconfirmedOrders: IDB iterate failed: ${o.message}`),{ok:!1,code:"IDB_ERROR",message:o.message}}if(t.length===0)return{ok:!0,results:r.thresholdsHours.map(o=>({thresholdHours:o,ids:[]}))};let now=Date.now();let results=r.thresholdsHours.map(h=>{let cutoff=now-h*3600000;let ids=t.filter(o=>o.orderDate<=cutoff).map(o=>o.orderId);return{thresholdHours:h,ids:ids}});return{ok:!0,results:results}}'
    ),
    # Translate prepare: v2.3.4 = _r(), v2.0.x = Et()
    (
        "_r() v2.3.4 — translate prepare → client-side",
        "async function _r(",
        "/api/v1/translate/lot/prepare",
        'async function _r(e){try{let src=e.source||{};let requests=[];let fields=["title","description"];for(let f of fields){let text=src[f];if(!text||!text.trim())continue;let encoded=encodeURIComponent(text.trim());let url="https://translate.googleapis.com/translate_a/single?client=gtx&sl=ru&tl=en&dt=t&q="+encoded;requests.push({field:f,url:url})}if(requests.length===0)return{ok:!1,code:"EMPTY_SOURCE",message:"No text to translate"};return{ok:!0,requests:requests}}catch(t){return S("prepareTranslate: local generation failed: "+t.message),{ok:!1,code:"LOCAL_ERROR",message:t.message}}}'
    ),
    # v2.3.5 translate prepare: Lr()
    (
        "Lr() v2.3.5 — translate prepare → client-side",
        "async function Lr(",
        "/api/v1/translate/lot/prepare",
        'async function Lr(e){try{let src=e.source||{};let requests=[];let fields=["title","description"];for(let f of fields){let text=src[f];if(!text||!text.trim())continue;let encoded=encodeURIComponent(text.trim());let url="https://translate.googleapis.com/translate_a/single?client=gtx&sl=ru&tl=en&dt=t&q="+encoded;requests.push({field:f,url:url})}if(requests.length===0)return{ok:!1,code:"EMPTY_SOURCE",message:"No text to translate"};return{ok:!0,requests:requests}}catch(t){return S("prepareTranslate: local generation failed: "+t.message),{ok:!1,code:"LOCAL_ERROR",message:t.message}}}'
    ),
    (
        "Et() v2.0.x — translate prepare → client-side",
        "async function Et(",
        "/api/v1/translate/lot/prepare",
        'async function Et(e){try{let src=e.source||{};let requests=[];let fields=["title","description"];for(let f of fields){let text=src[f];if(!text||!text.trim())continue;let encoded=encodeURIComponent(text.trim());let url="https://translate.googleapis.com/translate_a/single?client=gtx&sl=ru&tl=en&dt=t&q="+encoded;requests.push({field:f,url:url})}if(requests.length===0)return{ok:!1,code:"EMPTY_SOURCE",message:"No text to translate"};return{ok:!0,requests:requests}}catch(t){return k("prepareTranslate: local generation failed: "+t.message),{ok:!1,code:"LOCAL_ERROR",message:t.message}}}'
    ),
    # Telemetry / lifecycle / install / uninstall / funnel events
    (
        "za() v2.3.4 — telemetry/report → blocked",
        "async function za(",
        "/api/v1/r",
        'async function za(){return null}'
    ),
    (
        "Ct() v2.3.4/v2.3.5 — install tracking → blocked",
        "async function Ct(",
        "/api/v1/extension/installed",
        'async function Ct(e){}'
    ),
    (
        "fn() v2.3.4 — lifecycle install/update event → blocked",
        "function fn(",
        "Ct({installId",
        'function fn(e){}'
    ),
    (
        "ze() v2.3.4/v2.3.5 — uninstall URL tracking → blocked",
        "async function ze(",
        "setUninstallURL",
        'async function ze(){}'
    ),
    (
        "$r() v2.3.4 — funnel events → blocked",
        "async function $r(",
        "/api/v1/extension/event",
        'async function $r(e){}'
    ),
    (
        "Lc() v2.3.4 — settings snapshot → blocked",
        "async function Lc(",
        "/api/v1/settings",
        'async function Lc(e){return{ok:!0,nextIntervalMs:null,status:null}}'
    ),
    (
        "er() v2.3.4 — server version check → blocked",
        "async function er(",
        "/api/v1/extension/version",
        'async function er(){return null}'
    ),
    (
        "rr() v2.3.4 — changelog fetch → disabled",
        "async function rr(",
        "/api/v1/extension/changelog",
        'async function rr(){return[]}'
    ),
    (
        "os() v2.3.4 — auto extension reload → disabled",
        "function os(",
        "chrome.runtime.reload",
        'function os(){}'
    ),
    # Nickname color submit: делаем локальным, чтобы не упираться в серверную проверку.
    # Без аккаунта сохраняем выбор в отдельный ключ f7ckNickSelection,
    # чтобы content-модуль F7CK_OWN_NICK_MODULE мог показать стиль на страницах.
    (
        "Rt() v2.3.4/v2.3.5 — nickname color → local no-fail",
        "async function Rt(",
        "/me/funpay/nickname-color",
        'async function Rt(e){let t=e?.selection??{color:null,font:null,effect:null};try{let n=await V();n?await _({...n,nicknameColor:e?.styleKey??null,nicknameSelection:t}):await chrome.storage.local.set({f7ckNickSelection:t})}catch{}return{ok:!0,selection:t}}'
    ),
    # ─── v2.3.5 telemetry / lifecycle (функции переименованы) ───
    (
        "Za() v2.3.5 — telemetry/report → blocked",
        "async function Za(",
        "/api/v1/r",
        'async function Za(){return null}'
    ),
    (
        "mn() v2.3.5 — lifecycle install/update event → blocked",
        "function mn(",
        "Ct({installId",
        'function mn(e){}'
    ),
    (
        "Br() v2.3.5 — funnel events → blocked",
        "async function Br(",
        "/api/v1/extension/event",
        'async function Br(e){}'
    ),
    (
        "Nc() v2.3.5 — settings snapshot → blocked",
        "async function Nc(",
        "/api/v1/settings",
        'async function Nc(e){return{ok:!0,nextIntervalMs:null,status:null}}'
    ),
    (
        "tr() v2.3.5 — server version check → blocked",
        "async function tr(",
        "/api/v1/extension/version",
        'async function tr(){return null}'
    ),
    (
        "nr() v2.3.5 — changelog fetch → disabled",
        "async function nr(",
        "/api/v1/extension/changelog",
        'async function nr(){return[]}'
    ),
    (
        "as() v2.3.5 — auto extension reload → disabled",
        "function as(",
        "chrome.runtime.reload",
        'function as(){}'
    ),
    # v2.4.3
    (
        'rn() v2.4.3 — orders export → client-side',
        'async function rn(',
        '/orders/export',
        'async function rn(e,n,r,t,o,a,s){let orders=o.map(h=>$u(h,s?.get(h.orderId)??null));let count=orders.length;let fname="funpaylitebot-"+e+"-export."+n;if(n==="json"){let json=JSON.stringify(orders,null,2);let bytes=new TextEncoder().encode(json);return{ok:!0,file:{base64:Hu(bytes),filename:fname,mime:"application/json",count:count}}}let header=["orderId","description","subcategory","price","currency","counterUsername","counterId","status","orderDateMs","orderDateText","costPrice","costCurrency"];let csvRows=[header.join(",")];for(let ord of orders){let row=header.map(h=>{let v=ord[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);return{ok:!0,file:{base64:Hu(allBytes),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    (
        'Zr() v2.4.3 — finances export → client-side',
        'async function Zr(',
        '/finances/export',
        'async function Zr(e,n,r,t,o){let txs=t.map(Pu);let count=txs.length;let fname="funpaylitebot-finances-export."+e;if(e==="json"){let json=JSON.stringify(txs,null,2);let bytes=new TextEncoder().encode(json);return{ok:!0,file:{base64:vu(bytes),filename:fname,mime:"application/json",count:count}}}let header=["id","dateMs","txType","status","title","signed","currency","refOrderId"];let csvRows=[header.join(",")];for(let tx of txs){let row=header.map(h=>{let v=tx[h];if(v===null||v===undefined)return"";let sv=String(v);if(sv.includes(",")||sv.includes(String.fromCharCode(34))||sv.includes(String.fromCharCode(10))||sv.includes(String.fromCharCode(13)))return String.fromCharCode(34)+sv.replace(/"/g,String.fromCharCode(34)+String.fromCharCode(34))+String.fromCharCode(34);return sv});csvRows.push(row.join(","))}let csv=csvRows.join(String.fromCharCode(13,10));let bom=new Uint8Array([239,187,191]);let csvBytes=new TextEncoder().encode(csv);let allBytes=new Uint8Array(bom.length+csvBytes.length);allBytes.set(bom);allBytes.set(csvBytes,bom.length);return{ok:!0,file:{base64:vu(allBytes),filename:fname.replace(".xlsx",".csv"),mime:"text/csv",count:count}}}'
    ),
    (
        'cs() v2.4.3 — unconfirmed filter → client-side',
        'async function cs(',
        '/orders/unconfirmed/filter',
        'async function cs(e,r){let t=[];try{await e.db.iterateByDate(null,null,o=>{o.orderStatus==="paid"&&t.push({orderId:o.orderId,orderDate:o.orderDate})})}catch(o){return T(`listUnconfirmedOrders: IDB iterate failed: ${o.message}`),{ok:!1,code:"IDB_ERROR",message:o.message}}if(t.length===0)return{ok:!0,results:r.thresholdsHours.map(o=>({thresholdHours:o,ids:[]}))};let now=Date.now();let results=r.thresholdsHours.map(h=>{let cutoff=now-h*3600000;let ids=t.filter(o=>o.orderDate<=cutoff).map(o=>o.orderId);return{thresholdHours:h,ids:ids}});return{ok:!0,results:results}}'
    ),
    (
        'Tn() v2.4.3 — translate prepare → client-side',
        'async function Tn(',
        '/api/v1/translate/lot/prepare',
        'async function Tn(e){try{let src=e.source||{};let requests=[];let fields=["title","description","paymentMsg"];for(let f of fields){let text=src[f];if(!text||!text.trim())continue;let encoded=encodeURIComponent(text.trim());let url="https://translate.googleapis.com/translate_a/single?client=gtx&sl=ru&tl=en&dt=t&q="+encoded;requests.push({field:f,url:url})}if(requests.length===0)return{ok:!1,code:"EMPTY_SOURCE",message:"No text to translate"};return{ok:!0,requests:requests}}catch(t){return T("prepareTranslate: local generation failed: "+t.message),{ok:!1,code:"LOCAL_ERROR",message:t.message}}}'
    ),
    (
        'Sc() v2.4.3 — telemetry/report → blocked',
        'async function Sc(',
        '/api/v1/r',
        'async function Sc(){return null}'
    ),
    (
        'lr() v2.4.3 — install tracking → blocked',
        'async function lr(',
        '/api/v1/extension/installed',
        'async function lr(e){}'
    ),
    (
        'Ro() v2.4.3 — lifecycle install/update event → blocked',
        'function Ro(',
        'lr({installId',
        'function Ro(e){}'
    ),
    (
        'gt() v2.4.3 — uninstall URL tracking → cleared',
        'async function gt(',
        'setUninstallURL',
        'async function gt(){await chrome.runtime.setUninstallURL("")}'
    ),
    (
        'In() v2.4.3 — funnel events → blocked',
        'async function In(',
        '/api/v1/extension/event',
        'async function In(e){}'
    ),
    (
        'af() v2.4.3 — settings snapshot → blocked',
        'async function af(',
        '/api/v1/settings',
        'async function af(e){return{ok:!0,nextIntervalMs:null,status:null}}'
    ),
    (
        'Fr() v2.4.3 — server version check → blocked',
        'async function Fr(',
        '/api/v1/extension/version',
        'async function Fr(){return null}'
    ),
    (
        'Br() v2.4.3 — changelog fetch → disabled',
        'async function Br(',
        '/api/v1/extension/changelog',
        'async function Br(){return[]}'
    ),
    (
        'Pc() v2.4.3 — auto extension reload → disabled',
        'function Pc(',
        'chrome.runtime.reload',
        'function Pc(){}'
    ),
    (
        'zt() v2.4.3 — nickname style → local storage',
        'async function zt(',
        '/me/funpay/nickname-color',
        'async function zt(e,r){let selection=e?.selection??{color:null,font:null,effect:null};try{let data=await chrome.storage.local.get("authUser"),updates={f7ckNickSelection:selection};if(data.authUser)updates.authUser={...data.authUser,nicknameColor:e?.styleKey??null,nicknameSelection:selection};await chrome.storage.local.set(updates);return{ok:!0,selection}}catch(error){return{ok:!1,code:"STORAGE_ERROR",message:String(error?.message??error)}}}'
    ),
    (
        'Hn() v2.4.3 — nickname style load → local storage',
        'async function Hn(',
        '/me/funpay/nickname-color',
        'async function Hn(){try{let data=await chrome.storage.local.get(["authUser","f7ckNickSelection"]);return data.f7ckNickSelection??data.authUser?.nicknameSelection??{color:null,font:null,effect:null}}catch{return{color:null,font:null,effect:null}}}'
    ),
    # v2.4.3 hidden / marketing telemetry
    (
        'Gr() v2.4.3 lite-stat telemetry blocked',
        'async function Gr(',
        '/api/v1/extension/lite-stat',
        'async function Gr(){}'
    ),
    (
        'Fa() v2.4.3 winback event telemetry blocked',
        'async function Fa(',
        '/me/offer/event',
        'async function Fa(){return null}'
    ),
    (
        'Da() v2.4.3 winback offer personalization disabled',
        'async function Da(',
        '/me/offer',
        'async function Da(){return null}'
    ),

    # Installation analytics sent with the persistent install UUID.
    (
        'si() v2.4.3 theme install metric blocked',
        'async function si(',
        '/api/v1/themes/${encodeURIComponent(e)}/install',
        'async function si(){return{ok:!1}}'
    ),
    (
        'jr() v2.4.3 partner catalog request disabled',
        'async function jr(',
        '/api/v1/extension/partners',
        'async function jr(){return[]}'
    ),

]

# Модуль, дописываемый в конец content/c.js.
# Проблема: оригинальный Rt() после сохранения стиля писал его в кэш nicknameColors
# (через ya()), откуда content-скрипт красит ники на всех страницах. Локальный патч
# этого не делает — стиль не отображается. Модуль собирает CSS из выбранных
# color/font/effect по локальному каталогу nicknameStyles и подмешивает свой ник
# в кэш nicknameColors (ключ-стиль "__own__"), а также чистит его при сбросе.
CONTENT_APPEND_MODULE = r'''
/* === F7CK: own nickname style — local display injection === */
(function(){"use strict";try{
var F7CK_SEL_KEY="f7ckNickSelection";
function f7ckOwnNick(){try{var e=document.querySelector(".user-link-name");var t=e&&e.textContent?e.textContent.trim():"";return t||null}catch(err){return null}}
async function f7ckSyncOwnNick(){
try{
var st=await chrome.storage.local.get(["authUser",F7CK_SEL_KEY,"nicknameStyles","nicknameColors"]);
var colors=st.nicknameColors;if(!colors||typeof colors!="object")colors={styles:{},users:{}};
var nick=f7ckOwnNick();if(!nick)return;
var sel=(st.authUser&&st.authUser.nicknameSelection&&typeof st.authUser.nicknameSelection=="object")?st.authUser.nicknameSelection:st[F7CK_SEL_KEY];
var has=!!(sel&&typeof sel=="object"&&(sel.color||sel.font||sel.effect));
var cat=st.nicknameStyles;var arr=Array.isArray(cat)?cat:(cat&&cat.styles);
var css="";
if(has&&Array.isArray(arr)){
var parts=[];
for(var gi=0;gi<3;gi++){var k=sel[["color","font","effect"][gi]];if(!k)continue;
for(var si=0;si<arr.length;si++){var s=arr[si];if(s&&s.key===k&&typeof s.css=="string"&&s.css){parts.push(s.css);break}}
}
css=parts.join(";");
}
var styles=Object.assign({},colors.styles),users=Object.assign({},colors.users),dirty=false;
if(css){
if(users[nick]!=="__own__"||styles["__own__"]!==css){styles["__own__"]=css;users[nick]="__own__";dirty=true;}
}else if(users[nick]==="__own__"){
delete users[nick];delete styles["__own__"];dirty=true;
}
if(dirty)await chrome.storage.local.set({nicknameColors:Object.assign({},colors,{styles:styles,users:users,rev:Date.now().toString(36)+"-"+Math.random().toString(36).slice(2,8)})});
}catch(err){}
}
chrome.storage.onChanged.addListener(function(ch,area){
if(area!=="local")return;
if("authUser"in ch||F7CK_SEL_KEY in ch||"nicknameStyles"in ch||"nicknameColors"in ch)f7ckSyncOwnNick();
});
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",f7ckSyncOwnNick,{once:true});
f7ckSyncOwnNick();
}catch(err){}})();
/* === /F7CK own nickname style === */
'''


# ─── Утилиты поиска/замены функций ───────────────────────────
def detect_version(ext_dir: str):
    """Читает версию расширения из manifest.json."""
    path = os.path.join(ext_dir, "manifest.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f).get("version")
    except Exception:
        return None


def patch_versions(desc: str):
    """Версии из описания патча. None — универсальный (без пометки)."""
    vs = set()
    for maj_min, patch in re.findall(r"v(\d+\.\d+)\.(x|\d+)", desc):
        if patch == "x":
            vs.update(v for v in SUPPORTED_VERSIONS if v.startswith(maj_min + "."))
        else:
            vs.add(f"{maj_min}.{patch}")
    return vs or None


def version_applicable(desc: str, version: str) -> bool:
    vs = patch_versions(desc)
    return vs is None or version in vs


def find_function(content: str, func_start: str):
    """Находит границы функции, включая async и параметры по умолчанию."""
    signature = func_start.removeprefix("async ")
    match = re.search(r"(?<![\w$])(?:async\s+)?" + re.escape(signature), content)
    if not match:
        return None, None, None
    try:
        body = _js_group_end(content, match.end() - 1)
        while body < len(content) and content[body].isspace():
            body += 1
        if body == len(content) or content[body] != "{":
            return None, None, None
        end = _js_group_end(content, body)
        return match.start(), end, content[match.start():end]
    except ValueError:
        return None, None, None


def _js_string_end(text, start):
    quote = text[start]
    i = start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == quote:
            return i + 1
        elif quote == "`" and text.startswith("${", i):
            i = _js_group_end(text, i + 1)
        else:
            i += 1
    raise ValueError("Unterminated JavaScript string")


def _js_group_end(text, start):
    """Пропускает скобки, строки, шаблоны, комментарии и regex literals."""
    closing = {"(": ")", "[": "]", "{": "}"}[text[start]]
    regex_allowed = True
    word = ""
    i = start + 1
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == closing:
            return i + 1
        if ch in ")]}" and ch != closing:
            raise ValueError("Unbalanced JavaScript group")
        if text.startswith("//", i):
            end = text.find("\n", i + 2)
            i = len(text) if end == -1 else end + 1
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end == -1:
                raise ValueError("Unterminated JavaScript comment")
            i = end + 2
            continue
        if ch in "\"'`":
            i = _js_string_end(text, i)
            regex_allowed = False
        elif ch == "/" and regex_allowed:
            i += 1
            in_class = False
            while i < len(text):
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "[":
                    in_class = True
                elif text[i] == "]":
                    in_class = False
                elif text[i] == "/" and not in_class:
                    i += 1
                    break
                i += 1
            else:
                raise ValueError("Unterminated JavaScript regex")
            while i < len(text) and text[i].isalpha():
                i += 1
            regex_allowed = False
        elif ch in "([{":
            control = ch == "(" and word in {"if", "while", "for", "with", "switch", "catch"}
            i = _js_group_end(text, i)
            regex_allowed = control
        elif ch.isalnum() or ch in "_$":
            end = i + 1
            while end < len(text) and (text[end].isalnum() or text[end] in "_$"):
                end += 1
            word = text[i:end]
            regex_allowed = word in {"return", "throw", "case", "delete", "void", "typeof", "instanceof", "in", "of", "yield", "await", "else", "do"}
            i = end
            continue
        elif text[i:i + 2] in ("++", "--"):
            i += 2
        else:
            regex_allowed = ch != "."
            i += 1
        word = ""
    raise ValueError("Unterminated JavaScript group")


def apply_simple_patches(content: str, patches: list, version: str):
    """Применяет простые патчи (строка→строка), только для своей версии."""
    applied = failed = skipped = 0
    for desc, old, new in patches:
        if not version_applicable(desc, version):
            skipped += 1
            continue
        if content.count(old) == 1:
            content = content.replace(old, new, 1)
            ok(f"  {desc}")
            applied += 1
        elif old not in content and new in content:
            ok(f"  {desc} — уже применён")
            applied += 1
        else:
            warn(f"  {desc} — нет единственного совпадения!")
            failed += 1
    return content, applied, failed, skipped


def apply_function_patches(content: str, patches: list, version: str):
    """
    Применяет патчи функций, только для своей версии.
    patches: (desc, search_start, required_marker|None, new_code)
    required_marker защищает от замены одноимённой функции из другой версии.
    """
    applied = failed = skipped = 0

    for desc, search_start, marker, new_code in patches:
        if not version_applicable(desc, version):
            skipped += 1
            continue
        idx, end, old_func = find_function(content, search_start)
        if idx is None or (old_func != new_code and marker and marker not in old_func):
            warn(f"  {desc} — НЕ НАЙДЕНО, хотя версия должна поддерживаться!")
            failed += 1
            continue

        content = content[:idx] + new_code + content[end:]
        ok(f"  {desc}")
        applied += 1

    return content, applied, failed, skipped


def patch_content_c(ext_dir: str, version: str):
    """Патчит content/c.js"""
    path = os.path.join(ext_dir, "content", "c.js")
    if not os.path.exists(path):
        err(f"Файл не найден: {path}")
        return 0, 1, 0

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    content, a1, f1, s1 = apply_function_patches(content, CONTENT_FUNCTION_PATCHES, version)
    content, a2, f2, s2 = apply_simple_patches(content, CONTENT_SIMPLE_PATCHES, version)
    if f1 + f2:
        return a1 + a2, f1 + f2, s1 + s2

    # Дописываем модуль отображения своего стиля ника (универсален, идемпотентно)
    marker = "F7CK: own nickname style"
    if marker in content:
        warn("  Own nickname style module — уже есть")
    else:
        content += CONTENT_APPEND_MODULE
        ok("  Own nickname style module — добавлен")
        a2 += 1

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)

    return a1 + a2, f1 + f2, s1 + s2


def patch_background_b(ext_dir: str, version: str):
    """Патчит background/b.js"""
    path = os.path.join(ext_dir, "background", "b.js")
    if not os.path.exists(path):
        err(f"Файл не найден: {path}")
        return 0, 1, 0

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    content, a1, f1, s1 = apply_function_patches(content, BACKGROUND_FUNCTION_PATCHES, version)
    if f1:
        return a1, f1, s1

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)

    return a1, f1, s1


def patch_manifest(ext_dir: str):
    """Патчит manifest.json — удаляет update_url"""
    path = os.path.join(ext_dir, "manifest.json")
    if not os.path.exists(path):
        err(f"Файл не найден: {path}")
        return False

    with open(path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    if manifest.pop("update_url", None) is not None:
        ok("  update_url удалён из manifest.json")
    else:
        warn("  update_url уже удалён")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(manifest, ensure_ascii=False, indent=4) + "\n")
    return True


def patch_extension(ext_dir: str):
    """Проверяет пакет и собирает расширение в рабочей папке."""
    root = Path(ext_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise PatchError("manifest.json должен содержать объект JSON.")
    name = manifest.get("name", "")
    if not isinstance(name, str) or (name != "__MSG_extName__" and "FunPay" not in name):
        raise PatchError("Это не расширение FunPay Lite Bot.")
    version = manifest.get("version")
    if version not in SUPPORTED_VERSIONS:
        raise PatchError(
            f"Версия {version or 'неизвестна'} не поддерживается. "
            f"Поддерживаются: {', '.join(SUPPORTED_VERSIONS)}"
        )
    for relative in ("content/c.js", "background/b.js"):
        if not (root / relative).is_file():
            raise PatchError(f"В расширении отсутствует {relative}.")

    ok(f"Версия расширения: v{version}")
    header("Применение патчей")
    total_ok = total_fail = total_skip = 0
    for relative, patch in (("content/c.js", patch_content_c), ("background/b.js", patch_background_b)):
        print(f"\n{C.BOLD}{relative}:{C.END}")
        applied, failed, skipped = patch(str(root), version)
        total_ok += applied
        total_fail += failed
        total_skip += skipped
    if total_fail:
        raise PatchError(
            f"Не применилось патчей: {total_fail}. Код v{version} отличается от проверенного; "
            "готовая сборка не будет сохранена."
        )
    if not patch_manifest(str(root)):
        raise PatchError("Не удалось обновить manifest.json.")
    # Подписи Google больше не соответствуют изменённым файлам.
    metadata = root / "_metadata"
    if metadata.is_dir():
        shutil.rmtree(metadata)
    elif metadata.exists():
        metadata.unlink()
    return {"version": version, "applied": total_ok + 1, "skipped": total_skip}


# ─── Основной процесс ────────────────────────────────────────
def main(argv=None):
    parser = argparse.ArgumentParser(description="Локальный патчер FunPay Lite Bot")
    parser.add_argument("input", nargs="?", type=Path, help="Оригинальный CRX/ZIP; без аргумента — загрузка из Chrome Web Store")
    parser.add_argument("-o", "--output", type=Path, default=Path(OUTPUT_DIR), help="Папка готового расширения")
    parser.add_argument("--version", action="version", version=LATEST_VERSION)
    args = parser.parse_args(argv)
    print(f"\n{C.BOLD}FunPay Lite Bot Patcher v{LATEST_VERSION}{C.END}\n")

    try:
        output = args.output.absolute()
        if output.is_symlink() or output.resolve() in Path(__file__).resolve().parents:
            raise PatchError("Выбери отдельную папку для готового расширения.")
        if output.exists() and (not output.is_dir() or (any(output.iterdir()) and (
                detect_version(str(output)) not in SUPPORTED_VERSIONS
                or not (output / "content/c.js").is_file()
                or not (output / "background/b.js").is_file()))):
            raise PatchError(f"Папка {output} содержит посторонние файлы. Укажи другую через --output.")

        data = args.input.read_bytes() if args.input else download_crx()
        output.parent.mkdir(parents=True, exist_ok=True)
        # Старая сборка заменяется только после полного успеха во временной папке.
        working = Path(tempfile.mkdtemp(prefix=".f7ck-", dir=output.parent))
        previous = working / "previous"
        published = False
        try:
            staged = working / "extension"
            extract_crx(data, str(staged))
            summary = patch_extension(str(staged))
            if output.exists():
                output.rename(previous)
            try:
                staged.rename(output)
            except OSError:
                if previous.exists():
                    try:
                        previous.rename(output)
                    except OSError as restore_error:
                        raise PatchError(
                            f"Не удалось восстановить папку результата. Прежняя сборка сохранена в {previous}"
                        ) from restore_error
                raise
            published = True
        finally:
            # Не удаляем резервную копию, если откату помешала файловая система.
            if published or not previous.exists():
                shutil.rmtree(working)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        err(str(error))
        return 1

    header("Готово!")
    print(f"""
  Версия расширения: {summary['version']}
  Применено патчей: {summary['applied']}
  Пропущено (другие версии): {summary['skipped']}
  Расширение: {output}

  Как установить:
  1. Открой chrome://extensions/
  2. Включи «Режим разработчика».
  3. Нажми «Загрузить распакованное расширение» и выбери папку выше.
  4. Отключи оригинальное расширение и перезагрузи FunPay.
""")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
