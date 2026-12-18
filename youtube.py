import re
import warnings
warnings.formatwarning = lambda msg, cat, *args, **kwargs: f"   [ATENȚIE] {cat.__name__}: {msg}\n"
#!/usr/bin/env python3
import os, sys, time, queue, random, shutil, signal, platform, subprocess, threading
from concurrent.futures import ThreadPoolExecutor, as_completed

os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
if platform.system() != "Windows":
    tmp_cache = os.path.expanduser("~/.cache/yt-tmp")
    os.makedirs(tmp_cache, exist_ok=True)
    os.environ["TMPDIR"] = tmp_cache

stop_all = threading.Event()
print_lock = threading.Lock()
ISO_639_2 = {"ro": "rum", "en": "eng", "es": "spa", "fr": "fre", "de": "ger", "it": "ita", "pt": "por", "ru": "rus", "uk": "ukr", "hu": "hun", "bg": "bul", "el": "gre"}

def log(msg):
    with print_lock:
        print(msg, flush=True)

def handle_sigint(sig, frame):
    stop_all.set()
    log("\n[OPRIRE] Se închid toate firele în siguranță...")
    sys.exit(1)

signal.signal(signal.SIGINT, handle_sigint)
signal.signal(signal.SIGTERM, handle_sigint)

def resolve_ytdlp(custom_path):
    if custom_path and custom_path.lower() != "auto":
        expanded = os.path.expanduser(custom_path.strip('"').strip("'"))
        if os.path.isfile(expanded): return expanded
    local_dir = os.path.dirname(os.path.abspath(__file__))
    for name in ("yt-dlp", "yt-dlp.exe", "yt-dlp_linux", "yt-dlp_macos"):
        for base_d in (local_dir, os.getcwd()):
            cand = os.path.join(base_d, name)
            if os.path.isfile(cand): return cand
    return shutil.which("yt-dlp") or "yt-dlp"

def resolve_out_dir(custom_dir):
    if not custom_dir or custom_dir in (".", "curent"): return os.getcwd()
    expanded = os.path.abspath(os.path.expanduser(custom_dir.strip('"').strip("'")))
    os.makedirs(expanded, exist_ok=True)
    return expanded

def get_browser_cookies():
    if platform.system() == "Linux":
        brave_fp = os.path.expanduser("~/.var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser")
        ff_fp = os.path.expanduser("~/.var/app/org.mozilla.firefox/.mozilla/firefox")
        return (f"brave:{brave_fp}" if os.path.isdir(brave_fp) else "brave"), (f"firefox:{ff_fp}" if os.path.isdir(ff_fp) else "firefox")
    return "brave", "firefox"

def detect_tor_ports():
    ports, candidates = [], [9150, 9050, 9250, 9350]
    if platform.system() == "Linux":
        try:
            out = subprocess.check_output(["ss", "-tlpn"], stderr=subprocess.DEVNULL, text=True)
            for line in out.splitlines():
                if "tor" in line.lower() and "127.0.0.1:" in line:
                    part = line.split("127.0.0.1:")[1].split()[0]
                    if part.isdigit() and int(part) not in candidates: candidates.append(int(part))
        except Exception: pass
    for p in candidates:
        try:
            if subprocess.run(["curl", "-s", "--max-time", "3", "--socks5-hostname", f"127.0.0.1:{p}", "-I", "https://youtube.com"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0 and p not in ports:
                ports.append(p)
        except Exception: pass
    return ports
def clean_romanian_srt(srt_path, lang_code):
    if not lang_code or not lang_code.lower().startswith("ro"):
        return 0
    if not os.path.isfile(srt_path):
        return 0
    with open(srt_path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()

    auto_repls = [
        ("\u015e", "\u0218"), ("\u015f", "\u0219"),
        ("\u0162", "\u021a"), ("\u0163", "\u021b"),
        ("...", "\u2026"),
        (" .", "."), (" :", ":"), (" ,", ","), (" ;", ";"), (" !", "!"), (" ?", "?"),
        ("Â ", " "), ("\u00a0", " ")
    ]
    word_repls = [
        ("si", "și"), ("Si", "Și"), ("SI", "ȘI"),
        ("sa", "să"), ("Sa", "Să"),
        ("isi", "își"), ("Isi", "Își"),
        ("iti", "îți"), ("Iti", "Îți"),
        ("imi", "îmi"), ("Imi", "Îmi"),
        ("cand", "când"), ("Cand", "Când"),
        ("pana", "până"), ("Pana", "Până"),
        ("fara", "fără"), ("Fara", "Fără"),
        ("cat", "cât"), ("Cat", "Cât"),
        ("totusi", "totuși"), ("Totusi", "Totuși"),
        ("decat", "decât"), ("Decat", "Decât"),
        ("misto", "mișto"), ("Misto", "Mișto"),
    ]
    L_b = r"(?<![a-zA-ZăâîșțĂÂÎȘȚ0-9_])"
    R_b = r"(?![a-zA-ZăâîșțĂÂÎȘȚ0-9_])"

    auto_lines, prop_lines, word_changes = [], [], []
    for l_no, line in enumerate(lines, 1):
        if line.strip().isdigit() or "-->" in line:
            st = line.strip()
            auto_lines.append(st)
            prop_lines.append(st)
            continue
        s = line.strip()
        while "  " in s: s = s.replace("  ", " ")
        for old_c, new_c in auto_repls:
            s = s.replace(old_c, new_c)
        while "  " in s: s = s.replace("  ", " ")
        auto_lines.append(s)

        s_words = s
        if not re.search(r"\b(the|and|with|from|that|this|for|you|your|his|her|our|not|are|was|have|will|would|what|when|where|who|which|there|their|they|them|been|were|shall|unto|thee|thou|thy)\b", s, re.IGNORECASE):
            for w_old, w_new in word_repls:
                s_words = re.sub(L_b + w_old + R_b, w_new, s_words)
        prop_lines.append(s_words)
        if s_words != s:
            word_changes.append((l_no, s, s_words))

    final_lines = auto_lines
    if word_changes:
        print(f"\n   [CORECTARE RO] Propuneri de înlocuire cuvinte în {os.path.basename(srt_path)} ({len(word_changes)} linii):")
        for l_no, o_s, n_s in word_changes:
            print(f"     - Linia {l_no}: '{o_s}'  -->  '{n_s}'")
        ans = input("   Ești de acord să aplic aceste înlocuiri de cuvinte? [da / Enter = nu]: ").strip().lower()
        if ans in ("da", "d", "y", "yes"):
            final_lines = prop_lines
            log(f"   [CORECTARE RO] Aplicat înlocuirile la {len(word_changes)} linii în {os.path.basename(srt_path)}")
        else:
            log(f"   [CORECTARE RO] Înlocuirile de cuvinte au fost anulate (păstrat textul original + punctuație curată).")

    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(final_lines) + "\n")
    return len(word_changes)

def check_and_install_modules(need_tr, need_whisper, need_offline, need_socks=False, need_ffmpeg=False):
    if need_ffmpeg and not shutil.which("ffmpeg"):
        try:
            import static_ffmpeg
            static_ffmpeg.add_paths()
        except ImportError:
            print("\n[PROGRAM LIPSĂ] Nu ai instalat 'ffmpeg' (necesar pentru combinarea video/audio/subtitrări și tăiere).")
            ans = input("  Vrei să îl descarc și să îl instalez automat prin Python (static-ffmpeg)? [da / Enter = nu]: ").strip().lower()
            if ans in ("da", "d", "y", "yes"):
                print("  [INSTALARE] Se instalează 'static-ffmpeg'…")
                res = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "static-ffmpeg"])
                if res.returncode == 0:
                    import static_ffmpeg
                    static_ffmpeg.add_paths()
                    print("  [SUCCES] 'ffmpeg' și 'ffprobe' au fost instalate și activate!")
                else:
                    print("  [EROARE] Instalarea 'static-ffmpeg' a eșuat.")

    to_check = [
        ("curl_cffi", "curl-cffi", "imitarea amprentei TLS a browserului pentru yt-dlp"),
        ("mutagen", "mutagen", "scrierea metadatelor în fișierele media"),
        ("brotli", "brotli", "decompresia rapidă a paginilor web"),
    ]
    if need_tr:
        to_check.append(("deep_translator", "deep-translator", "traducerea online (Google)"))
    if need_socks:
        to_check.append(("socks", "pysocks", "conexiunile proxy SOCKS5 (Tor)"))
    if need_whisper:
        to_check.append(("faster_whisper", "faster-whisper", "generarea locală a subtitrărilor cu AI Whisper"))
    if need_offline:
        to_check.append(("argostranslate", "argostranslate", "traducerea paralelă 100% offline"))
    for bin_name, bin_desc in (("deno", "runtime-ul JavaScript recomandat pentru yt-dlp"), ("curl", "descărcarea rapidă HTTP/3")):
        if not shutil.which(bin_name):
            print(f"\n[UNEALTĂ LIPSĂ] Nu ai instalat '{bin_name}' ({bin_desc}).")
            ans = input("  Vrei să îl descarc și să îl instalez automat în ~/.local/bin? [da / Enter = nu]: ").strip().lower()
            if ans in ("da", "d", "y", "yes"):
                if os.path.isfile(os.path.expanduser("~/.local/bin/auto-update-tools")):
                    subprocess.run(["rm", "-f", os.path.expanduser("~/.cache/last_media_update")])
                    subprocess.run([os.path.expanduser("~/.local/bin/auto-update-tools")])
                else:
                    print(f"  [INFO] Rulează scriptul de instalare pentru '{bin_name}'.")

    for mod_name, pip_name, desc in to_check:
        try:
            __import__(mod_name)
        except ImportError:
            print(f"\n[MODUL LIPSĂ] Nu ai instalat '{pip_name}' (necesar pentru {desc}).")
            ans = input("  Vrei să îl descarc și să îl instalez automat acum? [da / Enter = nu]: ").strip().lower()
            if ans in ("da", "d", "y", "yes"):
                print(f"  [INSTALARE] Se instalează '{pip_name}'…")
                res = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", pip_name])
                print(f"  [{'SUCCES' if res.returncode == 0 else 'EROARE'}] '{pip_name}'.")
            else:
                print(f"  [INFO] S-a sărit peste '{pip_name}'.")

def download_extra_audio_drc(ytdlp_bin, brave_cookie, v_url, base_path):
    extra_files = []
    try:
        out_tpl = f"{base_path}.drc_%(format_id)s.%(ext)s"
        for d_lbl, d_ck in [("FIREFOX", ["--cookies-from-browser", "firefox"]), ("BRAVE", ["--cookies-from-browser", brave_cookie]), ("NORMAL", [])]:
            log(f"[ETAPA 3 - DRC] Verific pista audio Volum Stabil pe server prin {d_lbl}…")
            run_cmd([ytdlp_bin, "--no-warnings"] + d_ck + ["--no-playlist", "-f", "ba[format_id*=drc]", "-o", out_tpl, v_url])
            folder_t, prefix_t = os.path.dirname(base_path), os.path.basename(base_path) + ".drc_"
            if os.path.isdir(folder_t) and any(fn.startswith(prefix_t) and os.path.getsize(os.path.join(folder_t, fn)) > 0 for fn in os.listdir(folder_t)):
                log(f"[ETAPA 3 - DRC SUCCES {d_lbl}] Pista Volum Stabil descărcată de pe YouTube!")
                break
        folder, prefix = os.path.dirname(base_path), os.path.basename(base_path) + ".drc_"
        if os.path.isdir(folder):
            for fn in sorted(os.listdir(folder)):
                if fn.startswith(prefix) and os.path.getsize(os.path.join(folder, fn)) > 0:
                    extra_files.append(os.path.join(folder, fn))
    except Exception:
        pass
    return extra_files

def run_cmd(cmd):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = []
    for line in p.stdout:
        if stop_all.is_set(): p.kill(); break
        lines.append(line.strip())
    p.wait()
    return p.returncode, "\n".join(lines)

def get_playlist_urls(ytdlp_bin, brave_cookie, url, playlist_items):
    cmd = [ytdlp_bin, "--cookies-from-browser", brave_cookie, "--yes-playlist", "--flat-playlist", "--print", "webpage_url"]
    if playlist_items != "toate": cmd.extend(["--playlist-items", playlist_items])
    cmd.append(url)
    _, out = run_cmd(cmd)
    urls = [u.strip() for u in out.splitlines() if u.strip().startswith("http")]
    return urls if urls else [url]

def get_available_subs(ytdlp_bin, brave_cookie, url):
    _, out = run_cmd([ytdlp_bin, "--cookies-from-browser", brave_cookie, "--no-playlist", "--list-subs", url])
    if "has no subtitles" in out and "has no automatic captions" in out: return [], []
    manual, auto, section = [], [], None
    for line in out.splitlines():
        low = line.lower()
        if "available subtitles for" in low: section = "manual"; continue
        elif "available automatic captions for" in low: section = "auto"; continue
        if low.startswith("language") or line.startswith("[") or not line.strip(): continue
        parts = line.split()
        if parts and section in ("manual", "auto") and any(fmt in line for fmt in ("vtt", "srt", "ttml", "srv")):
            if section == "manual" and parts[0] not in manual: manual.append(parts[0])
            elif section == "auto" and parts[0] not in auto: auto.append(parts[0])
    return manual, auto

def pick_target_lang(manual, auto, preferred):
    all_langs = manual + [l for l in auto if l not in manual]
    if not all_langs: return None
    if preferred.lower() == "auto":
        for cand in ("ro", next((l for l in all_langs if l.endswith("-orig")), ""), "en"):
            if cand in all_langs: return cand
        return all_langs[0]
    return next((l for l in all_langs if l.lower() == preferred.lower()), None)

def find_srt_for_base(base_path, lang_code):
    direct = f"{base_path}.{lang_code}.srt"
    if os.path.isfile(direct) and os.path.getsize(direct) > 0: return direct
    folder, prefix = os.path.dirname(base_path), os.path.basename(base_path)
    if os.path.isdir(folder):
        for fn in os.listdir(folder):
            if fn.startswith(prefix) and fn.endswith(f".{lang_code}.srt") and "_torjob_" not in fn:
                full = os.path.join(folder, fn)
                if os.path.getsize(full) > 0: return full
    return None
def translate_srt_file(src_srt, dst_srt, target_lang="ro", tr_mode="auto", src_lang_hint="en"):
    with open(src_srt, "r", encoding="utf-8", errors="replace") as f:
        blocks = f.read().strip().split("\n\n")

    parsed, batch_texts, batch_indices, existing_map = [], [], [], {}
    if os.path.isfile(dst_srt) and os.path.getsize(dst_srt) > 0:
        with open(dst_srt, "r", encoding="utf-8", errors="replace") as ef:
            for eb in ef.read().strip().split("\n\n"):
                el = eb.splitlines()
                if len(el) >= 3 and "-->" in el[1]:
                    existing_map[f"{el[0]}\n{el[1]}"] = " ".join(el[2:]).strip()

    for idx, b in enumerate(blocks):
        lines = b.splitlines()
        if len(lines) >= 3 and "-->" in lines[1]:
            hdr = f"{lines[0]}\n{lines[1]}"
            text = " ".join(lines[2:]).strip()
            if hdr in existing_map and existing_map[hdr] and existing_map[hdr].lower() != text.lower():
                parsed.append([hdr, existing_map[hdr]])
            else:
                parsed.append([hdr, None])
                if text: batch_texts.append(text); batch_indices.append(idx)
        else: parsed.append([b, None])

    total_b = len(batch_texts)
    if total_b == 0:
        log("   [TRADUCERE] Toate replicile sunt deja traduse pe disc!"); return True

    def save_valid_only():
        out_b = [f"{h}\n{t}" if t is not None else blocks[idx_p] for idx_p, (h, t) in enumerate(parsed)]
        with open(dst_srt, "w", encoding="utf-8") as f: f.write("\n\n".join(out_b) + "\n")

    s_code = src_lang_hint.split("-")[0].lower() if src_lang_hint else "en"
    t_code = target_lang.split("-")[0].lower()
    if s_code == t_code:
        for t_orig, idx_o in zip(batch_texts, batch_indices): parsed[idx_o][1] = t_orig
        save_valid_only(); return True

    def get_char_chunks(max_chars=4000):
        chunks, cur_t, cur_i, cur_len = [], [], [], 0
        for k in range(total_b):
            if parsed[batch_indices[k]][1] is not None: continue
            t = batch_texts[k]
            add_len = len(t) + 5
            if cur_t and cur_len + add_len > max_chars:
                chunks.append((cur_t, cur_i))
                cur_t, cur_i, cur_len = [t], [batch_indices[k]], len(t)
            else:
                cur_t.append(t); cur_i.append(batch_indices[k]); cur_len += add_len
        if cur_t: chunks.append((cur_t, cur_i))
        return chunks

    translated_count = 0
    stages = ["google_tor", "mymemory_tor", "google_direct", "mymemory_direct", "offline"] if tr_mode == "auto" else ([tr_mode, "offline"] if tr_mode != "offline" else ["offline"])
    tor_ports = detect_tor_ports() if ("google_tor" in stages or "mymemory_tor" in stages) else []

    def http_google_req(text_block, proxy_url=None, alt_mode=False):
        import urllib.parse, requests
        uas = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
        ]
        px = {"http": proxy_url, "https": proxy_url} if proxy_url else None
        if not alt_mode:
            h1, h2 = "translate.googleapis", ".com/translate_a/single"
            u = f"https://{h1}{h2}?client=gtx&sl=auto&tl={t_code}&dt=t&q={urllib.parse.quote(text_block)}"
            r = requests.get(u, headers={"User-Agent": random.choice(uas)}, proxies=px, timeout=12)
            r.raise_for_status()
            data = r.json()
            return "".join(seg[0] for seg in data[0] if seg and seg[0])
        else:
            h1, h2 = "clients5.google", ".com/translate_a/t"
            u = f"https://{h1}{h2}?client=dict-chrome-ex&sl=auto&tl={t_code}&q={urllib.parse.quote(text_block)}"
            r = requests.get(u, headers={"User-Agent": random.choice(uas)}, proxies=px, timeout=12)
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list) and data:
                return data[0][0] if isinstance(data[0], list) else str(data[0])
            return "" 

    def http_mymemory_req(text_line, proxy_url=None):
        import urllib.parse, requests
        m1, m2 = "api.mymemory.translated", ".net/get"
        u = f"https://{m1}{m2}?q={urllib.parse.quote(text_line)}&langpair={s_code}|{t_code}"
        px = {"http": proxy_url, "https": proxy_url} if proxy_url else None
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, proxies=px, timeout=15)
        r.raise_for_status()
        tr_t = r.json().get("responseData", {}).get("translatedText", "")
        if not tr_t or "MYMEMORY WARNING" in tr_t.upper():
            raise RuntimeError("Limită MyMemory")
        return tr_t

    for stage in stages:
        if stop_all.is_set() or translated_count >= total_b: break
        if stage == "google_direct":
            log(f"   [3/5 GOOGLE DIRECT] Pornesc traducerea ({total_b} replici)…")
            try:
                for chunk, c_idxs in get_char_chunks(4000):
                    if stop_all.is_set(): return False
                    try:
                        res = http_google_req("\n|||\n".join(chunk), alt_mode=True)
                    except Exception:
                        res = http_google_req("\n|||\n".join(chunk), alt_mode=False)
                    parts = [p.strip() for p in res.split("|||")]
                    if len(parts) == len(chunk) and any(p.lower() != c.lower() for p, c in zip(parts, chunk)):
                        for j, tr_t in enumerate(parts): parsed[c_idxs[j]][1] = tr_t
                        translated_count += len(chunk); save_valid_only()
                        log(f"   [3/5 GOOGLE DIRECT] Traduse: {translated_count}/{total_b} ({int(translated_count*100/total_b)}%)")
                        time.sleep(0.4)
                    else: raise RuntimeError("Limită Google Direct")
            except Exception as e:
                log(f"   [INFO] Google Direct oprit ({e}) -> trec la MyMemory Direct...")
        elif stage == "mymemory_direct":
            log(f"   [4/5 MYMEMORY DIRECT] Pornesc traducerea pe Serverul 2…")
            try:
                for chunk, c_idxs in get_char_chunks(450):
                    if stop_all.is_set(): return False
                    res = http_mymemory_req(" ||| ".join(chunk))
                    parts = [p.strip() for p in res.split("|||")]
                    if len(parts) == len(chunk) and any(p.lower() != c.lower() for p, c in zip(parts, chunk)):
                        for j, tr_t in enumerate(parts): parsed[c_idxs[j]][1] = tr_t
                        translated_count += len(chunk); save_valid_only()
                        log(f"   [4/5 MYMEMORY DIRECT] Traduse: {translated_count}/{total_b} ({int(translated_count*100/total_b)}%)")
                        time.sleep(0.4)
                    else: raise RuntimeError("Limită MyMemory Direct")
            except Exception as e:
                log(f"   [INFO] MyMemory Direct oprit ({e}) -> trec la Google prin Tor...")
        elif stage == "google_tor":
            if not tor_ports:
                log("   [INFO] Niciun port Tor activ -> sar peste rutele Tor..."); continue
            log(f"   [1/5 GOOGLE TOR] Pornesc traducerea prin Tor (porturi: {tor_ports})…")
            try:
                tor_step = 0
                for chunk, c_idxs in get_char_chunks(4000):
                    if stop_all.is_set(): return False
                    ok_c = False
                    for attempt in range(12):
                        prt = tor_ports[(tor_step + attempt) % len(tor_ports)]
                        px_u = f"socks5h://g{random.randint(100000,999999)}:p@127.0.0.1:{prt}"
                        try:
                            res = http_google_req("\n|||\n".join(chunk), proxy_url=px_u, alt_mode=(attempt % 2 == 0))
                            parts = [p.strip() for p in res.split("|||")]
                            if len(parts) == len(chunk) and any(p.lower() != c.lower() for p, c in zip(parts, chunk)):
                                for j, tr_t in enumerate(parts): parsed[c_idxs[j]][1] = tr_t
                                translated_count += len(chunk); save_valid_only()
                                log(f"   [3/5 GOOGLE TOR :{prt}] Traduse: {translated_count}/{total_b} ({int(translated_count*100/total_b)}%)")
                                ok_c = True; tor_step += 1; break
                        except Exception:
                            pass
                    if not ok_c: raise RuntimeError("Blocaj Google pe nodurile Tor")
            except Exception as e:
                log(f"   [INFO] Google Tor oprit ({e}) -> trec la MyMemory prin Tor...")
        elif stage == "mymemory_tor":
            if not tor_ports: continue
            log(f"   [2/5 MYMEMORY TOR] Pornesc Serverul 2 prin Tor (porturi: {tor_ports})…")
            try:
                tor_step = 0
                for chunk, c_idxs in get_char_chunks(450):
                    if stop_all.is_set(): return False
                    ok_m = False
                    for attempt in range(6):
                        prt = tor_ports[(tor_step + attempt) % len(tor_ports)]
                        px_u = f"socks5h://m{random.randint(10000,99999)}:p@127.0.0.1:{prt}"
                        try:
                            res = http_mymemory_req(" ||| ".join(chunk), proxy_url=px_u)
                            parts = [p.strip() for p in res.split("|||")]
                            if len(parts) == len(chunk) and any(p.lower() != c.lower() for p, c in zip(parts, chunk)):
                                for j, tr_t in enumerate(parts): parsed[c_idxs[j]][1] = tr_t
                                translated_count += len(chunk); save_valid_only()
                                log(f"   [4/5 MYMEMORY TOR :{prt}] Traduse: {translated_count}/{total_b} ({int(translated_count*100/total_b)}%)")
                                ok_m = True; tor_step += 1; break
                        except Exception:
                            pass
                    if not ok_m: raise RuntimeError("Blocaj MyMemory pe nodurile Tor")
            except Exception as e:
                log(f"   [INFO] MyMemory Tor oprit ({e}) -> trec la Offline local (Argos)...")
        elif stage == "offline":
            try:
                import argostranslate.package, argostranslate.translate
                installed = argostranslate.package.get_installed_packages()
                if not any(x.from_code == s_code and x.to_code == t_code for x in installed):
                    log(f"   [4/4 OFFLINE] Se descarcă modelul local ({s_code} -> {t_code})...")
                    argostranslate.package.update_package_index()
                    avail = argostranslate.package.get_available_packages()
                    pkg = next((x for x in avail if x.from_code == s_code and x.to_code == t_code), None)
                    if pkg: argostranslate.package.install_from_path(pkg.download())
                    else: log(f"   [EROARE OFFLINE] Nu există pachet Argos pentru {s_code} -> {t_code}."); return False
                rem_texts = [batch_texts[k] for k in range(total_b) if parsed[batch_indices[k]][1] is None]
                rem_idxs = [batch_indices[k] for k in range(total_b) if parsed[batch_indices[k]][1] is None]
                chunks = [(i // 50 + 1, rem_texts[i:i+50], rem_idxs[i:i+50]) for i in range(0, len(rem_texts), 50)]
                log(f"   [5/5 OFFLINE PARALEL] Se traduc ultimele {len(rem_texts)} replici ({s_code} -> {t_code}) pe 4 fire CPU...")
                start_t, lock = time.time(), threading.Lock()
                def off_worker(c_texts, c_idxs):
                    res_map = {}
                    for orig_t, idx_w in zip(c_texts, c_idxs):
                        if stop_all.is_set(): break
                        res_map[idx_w] = argostranslate.translate.translate(orig_t, s_code, t_code)
                    return res_map
                with ThreadPoolExecutor(max_workers=4) as ex:
                    futures = [ex.submit(off_worker, ct, ci) for _, ct, ci in chunks]
                    for fut in as_completed(futures):
                        if stop_all.is_set(): return False
                        res_map = fut.result()
                        with lock:
                            for k_idx, val_tr in res_map.items(): parsed[k_idx][1] = val_tr; translated_count += 1
                            save_valid_only()
                            log(f"   [5/5 OFFLINE PARALEL] Real traduse: {translated_count}/{total_b} ({min(100, int(translated_count*100/total_b))}%) | Timp: {int(time.time()-start_t)}s")
            except Exception as e:
                log(f"   [EROARE OFFLINE] {e}"); save_valid_only(); return False
    return translated_count == total_b

def fmt_srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def generate_whisper_srt(ytdlp_bin, brave_cookie, v_url, existing_video, base_path, model_size="small"):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        log("[ATENȚIE] Lipsește 'faster-whisper'.")
        return None
    audio_src = existing_video if (existing_video and os.path.isfile(existing_video)) else None
    temp_audio = None
    try:
        if not audio_src:
            tmp_dir = os.environ.get("TMPDIR", os.path.expanduser("~"))
            temp_base = os.path.join(tmp_dir, f"yt_aud_{os.getpid()}_{random.randint(1000,9999)}")
            log("   [WHISPER] Se descarcă pista audio temporară pentru transcriere…")
            run_cmd([ytdlp_bin, "--no-warnings", "--cookies-from-browser", brave_cookie, "--no-playlist", "-f", "bestaudio", "-o", f"{temp_base}.%(ext)s", v_url])
            for fn in os.listdir(tmp_dir):
                if fn.startswith(os.path.basename(temp_base)): temp_audio = os.path.join(tmp_dir, fn); audio_src = temp_audio; break
        if not audio_src or not os.path.isfile(audio_src): return None
        log(f"   [WHISPER] Se transcrie audio local cu modelul '{model_size}'…")
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, info = model.transcribe(audio_src, beam_size=5)
        det_lang = getattr(info, "language", "en") or "en"
        out_srt_orig = f"{base_path}.{det_lang}.srt"
        log(f"   [WHISPER] Limbă detectată: '{det_lang}' -> {os.path.basename(out_srt_orig)}")
        tot_dur = getattr(info, "duration", 0) or 0
        last_pct = -5
        with open(out_srt_orig, "w", encoding="utf-8") as f:
            for idx, seg in enumerate(segments, 1):
                if stop_all.is_set(): break
                f.write(f"{idx}\n{fmt_srt_time(seg.start)} --> {fmt_srt_time(seg.end)}\n{seg.text.strip()}\n\n")
                f.flush()
                if tot_dur > 0:
                    pct = min(100, int(seg.end * 100 / tot_dur))
                    if pct >= last_pct + 5 or pct == 100:
                        last_pct = pct
                        os.fsync(f.fileno())
                        log(f"   [WHISPER {pct}% - SALVAT PE DISC] ({fmt_srt_time(seg.end)[:8]} / {fmt_srt_time(tot_dur)[:8]}) -> {seg.text.strip()[:45]}")
        if stop_all.is_set(): return None
        return out_srt_orig if (os.path.isfile(out_srt_orig) and os.path.getsize(out_srt_orig) > 0) else None
    except Exception as e:
        log(f"[EROARE WHISPER] {e}"); return None
    finally:
        if temp_audio and os.path.isfile(temp_audio):
            try: os.remove(temp_audio)
            except Exception: pass

def ask_step(title, hint, default_val):
    print(f"\n► {title}\n  ({hint})")
    val = input(f"  Valoare [Enter = {default_val}]: ").strip()
    return val if val else str(default_val)

def parse_dl_mode(val):
    return "sub" if val.strip().lower() in ("2", "sub", "s", "subtitrare", "doar sub", "only") else "tot"

def interactive_wizard(url, dl_mode, audio_mode, sub_lang, fallback_ai, w_model, tr_mode, out_dir, mb, v_jobs, t_jobs, t_mode, pl_items, yt_path):
    print("\n============================================================")
    print("         CONFIGURARE DESCĂRCARE YOUTUBE & SUBTITRĂRI")
    print("============================================================")
    if not url:
        url = input("\n► 1. LINK YOUTUBE (fără ghilimele): ").strip()
        if not url: sys.exit(1)
    else:
        url = ask_step("1. LINK YOUTUBE", "fără ghilimele", url).strip()
    dl_mode = parse_dl_mode(ask_step("2. CE DESCĂRCĂM?", "1 = Tot (Video + Sub) | 2 = Doar Subtitrarea (.srt)", dl_mode))
    if dl_mode == "tot":
        a_map = {"1": "toate", "2": "original", "3": "drc-server", "4": "drc-local"}
        a_in = ask_step("2b. PISTE AUDIO ÎN MKV", "1 = toate (+DRC +Boost) | 2 = original | 3 = drc-server | 4 = drc-local", audio_mode).lower()
        audio_mode = a_map.get(a_in, a_in)
    l_map = {"1": "ro", "2": "en", "3": "auto"}
    l_in = ask_step("3. LIMBA SUBTITRĂRII", "1 = ro | 2 = en | 3 = auto (sau ex: es, de, fr)", sub_lang).lower()
    sub_lang = l_map.get(l_in, l_in)
    f_map = {"1": "da", "2": "nu"}
    f_in = ask_step("4. REZERVĂ TRADUCERE + WHISPER LOCAL", "1 = da | 2 = nu (doar YouTube)", fallback_ai).lower()
    fallback_ai = f_map.get(f_in, f_in)
    if fallback_ai == "da":
        w_map = {"1": "small", "2": "base", "3": "tiny"}
        w_in = ask_step("4b. MODEL WHISPER AI", "1 = small (precis) | 2 = base (echilibrat) | 3 = tiny (rapid)", w_model).lower()
        w_model = w_map.get(w_in, w_in)
        tr_map = {"1": "auto", "2": "offline", "3": "google_tor", "4": "google_direct"}
        tr_in = ask_step("4c. MOD TRADUCERE", "1 = auto | 2 = offline (doar local) | 3 = google_tor | 4 = google_direct", tr_mode).lower()
        tr_mode = tr_map.get(tr_in, tr_in)
    out_dir = ask_step("5. FOLDER DESTINAȚIE", "Calea unde se salvează fișierele ('.' = folderul curent)", out_dir)
    if dl_mode == "tot": mb = int(ask_step("6. LIMITĂ DIMENSIUNE FIȘIER (MB)", "ex: 55, 500, 1444", mb))
    v_jobs = int(ask_step("7. FIRE PARALELE (Video / Titluri)", "recomandat: 2 sau 3", v_jobs))
    t_jobs = int(ask_step("8. SUB-FIRE TOR PARALELE", "ex: 5 sau 8", t_jobs))
    tm_in = ask_step("9. MOD CĂUTARE TOR", "1 = bucla (sau număr maxim, ex: 30)", t_mode).lower()
    t_mode = "bucla" if tm_in == "1" else tm_in
    pl_in = ask_step("10. SELECȚIE PLAYLIST", "1 = toate (sau interval, ex: 1-5)", pl_items).lower()
    pl_items = "toate" if pl_in == "1" else pl_in
    yt_in = ask_step("11. EXECUTABIL YT-DLP", "1 = auto (sau calea completă către yt-dlp)", yt_path)
    yt_path = "auto" if yt_in == "1" else yt_in
    return url, dl_mode, audio_mode, sub_lang, fallback_ai, w_model, tr_mode, out_dir, mb, v_jobs, t_jobs, t_mode, pl_items, yt_path
def main():
    if not sys.stdin.isatty():
        print('ATENȚIE: Ai uitat ghilimelele! Folosește: youtube "LINK" sub'); sys.exit(1)
    args = sys.argv[1:]
    input_url = args[0] if len(args) > 0 else ""
    dl_mode, rest = None, args[1:]
    if rest and rest[0].lower() in ("tot", "sub", "1", "2", "s"): dl_mode = parse_dl_mode(rest[0]); rest = rest[1:]
    elif rest and rest[-1].lower() in ("tot", "sub", "1", "2", "s"): dl_mode = parse_dl_mode(rest[-1]); rest = rest[:-1]
    sub_lang = "ro"
    if rest and not rest[0].isdigit(): sub_lang = rest[0]; rest = rest[1:]
    audio_mode, fallback_ai, w_model, tr_mode = "toate", "da", "small", "auto"
    mb = int(rest[0]) if len(rest) > 0 else 1444
    video_jobs = int(rest[1]) if len(rest) > 1 else 2
    tor_jobs = int(rest[2]) if len(rest) > 2 else 5
    max_tor_tries = rest[3] if len(rest) > 3 else "bucla"
    playlist_items = rest[4] if len(rest) > 4 else "toate"
    ytdlp_custom = rest[5] if len(rest) > 5 else "auto"
    out_dir_raw = rest[6] if len(rest) > 6 else "."

    if not input_url:
        input_url, dl_mode, audio_mode, sub_lang, fallback_ai, w_model, tr_mode, out_dir_raw, mb, video_jobs, tor_jobs, max_tor_tries, playlist_items, ytdlp_custom = interactive_wizard(
            input_url, "tot", audio_mode, sub_lang, fallback_ai, w_model, tr_mode, out_dir_raw, mb, video_jobs, tor_jobs, max_tor_tries, playlist_items, ytdlp_custom)
    elif dl_mode is None:
        dl_mode = parse_dl_mode(input("Ce descărcăm? [1 = Tot (Video + Sub) | 2 = Doar Subtitrarea] [Enter = 1]: "))

    ytdlp_bin, target_dir = resolve_ytdlp(ytdlp_custom), resolve_out_dir(out_dir_raw)
    brave_cookie, firefox_cookie = get_browser_cookies()
    socks_ports = detect_tor_ports()
    while not socks_ports:
        print("\n============================================================")
        print("  [ATENȚIE TOR] Tor NU este pornit (niciun port SOCKS activ)!")
        print("  Fără Tor, descărcarea/traducerea va folosi doar IP-ul direct.")
        print("============================================================")
        ans_t = input("  Pornește Tor Browser / tor și apasă [1] pentru reverificare (sau [Enter] să continui fără Tor): ").strip()
        if ans_t == "1":
            socks_ports = detect_tor_ports()
            if socks_ports:
                print(f"  [SUCCES TOR] Tor detectat pe porturile: {socks_ports}!")
        else:
            break

    keep_aux = True
    if "--only-mkv" in sys.argv:
        keep_aux = False
    elif "--keep-aux" in sys.argv:
        keep_aux = True
    elif dl_mode != "sub":
        ans_aux = input("Păstrăm și fișierele auxiliare (audio separat, .srt, brute)? [1 = Da (subdirector) | 2 = Doar MKV] [Enter = 1]: ").strip()
        if ans_aux == "2":
            keep_aux = False

    while True:

        print("\n============================================================")
        print("               REZUMAT CONFIGURAȚIE CURENTĂ")
        print("============================================================")
        print(f"  1. Link YouTube:     {input_url}")
        print(f"  2. Mod descărcare:   {'DOAR SUBTITRARE (.srt)' if dl_mode == 'sub' else f'TOT (Video + Sub + Audio: {audio_mode})'}")
        print(f"  3. Limbă subtitrare: {sub_lang}")
        print(f"  4. Rezervă AI:       {fallback_ai.upper()} (Whisper: {w_model} | Traducere: {tr_mode})")
        print(f"  5. Folder salvare:   {target_dir}")
        print(f"  6. Limită tăiere:    {'nu se aplică (doar sub)' if dl_mode == 'sub' else f'{mb} MB'}")
        print(f"  7. Fire paralele:    {video_jobs}")
        print(f"  8. Sub-fire Tor:     {tor_jobs} (Porturi active: {socks_ports if socks_ports else 'niciunul'})")
        print(f"  9. Mod căutare Tor:  {max_tor_tries}")
        print(f" 10. Selecție listă:   {playlist_items}")
        print(f" 11. Executabil:       {ytdlp_bin} ({platform.system()})")
        print("============================================================")
        if input("Apasă [Enter] pentru start sau [n] pentru modificare: ").strip().lower() != "n": break
        input_url, dl_mode, audio_mode, sub_lang, fallback_ai, w_model, tr_mode, out_dir_raw, mb, video_jobs, tor_jobs, max_tor_tries, playlist_items, ytdlp_custom = interactive_wizard(
            input_url, dl_mode, audio_mode, sub_lang, fallback_ai, w_model, tr_mode, out_dir_raw, mb, video_jobs, tor_jobs, max_tor_tries, playlist_items, ytdlp_custom)
        ytdlp_bin, target_dir, socks_ports = resolve_ytdlp(ytdlp_custom), resolve_out_dir(out_dir_raw), detect_tor_ports()

    if fallback_ai == "da":
        check_and_install_modules(need_tr=(tr_mode == "google"), need_whisper=True, need_offline=(tr_mode == "offline"), need_socks=bool(socks_ports))

    log("\n[INFO] Se verifică lista de videoclipuri…")
    urls = get_playlist_urls(ytdlp_bin, brave_cookie, input_url, playlist_items)
    if len(urls) == 1:
        manual_l, auto_l = get_available_subs(ytdlp_bin, brave_cookie, urls[0])
        print("\n============================================================")
        if not manual_l and not auto_l:
            print("  INFO: Acest videoclip NU are subtitrări pe YouTube.")
            if fallback_ai == "da": print("  -> Se va folosi automat WHISPER LOCAL + TRADUCERE!")
        else:
            print("           LIMBI DE SUBTITRARE DISPONIBILE PE YOUTUBE")
            print("============================================================")
            print(f"  Manuale:       {', '.join(manual_l) if manual_l else 'niciuna'}")
            auto_preview = ', '.join(auto_l[:15]) + (f" ... (+{len(auto_l)-15} limbi)" if len(auto_l) > 15 else "")
            print(f"  Auto-traduse:  {auto_preview if auto_l else 'niciuna'}")
        print("============================================================")

    session_stamp = "youtube_" + time.strftime("%Y-%m-%d_%H-%M-%S")
    target_dir = os.path.join(target_dir, session_stamp)
    os.makedirs(target_dir, exist_ok=True)
    log(f"[INFO] Pornit procesarea în '{target_dir}' pentru {len(urls)} element(e)…\n")
    no_subs_list, subs_ok_list, stats_lock = [], [], threading.Lock()
    q_video, q_sub, q_cut = queue.Queue(), queue.Queue(), queue.Queue()
    for idx, u in enumerate(urls, 1): q_video.put((idx, len(urls), u))

    def video_worker():
        while not stop_all.is_set():
            try: idx, total, url = q_video.get_nowait()
            except queue.Empty: break
            out_template = os.path.join(target_dir, "%(title)s [%(id)s].%(ext)s")
            if dl_mode == "sub":
                log(f"[ETAPA 1 - TITLU {idx}/{total}] Se preia numele fișierului: {url}")
                _, out = run_cmd([ytdlp_bin, "--no-warnings", "--cookies-from-browser", brave_cookie, "--no-playlist", "--restrict-filenames", "--print", "filename", "-o", out_template, url])
                lines = [l.strip() for l in out.splitlines() if l.strip() and not l.startswith(("WARNING:", "ERROR:"))]
                if lines:
                    base_no_ext, _ = os.path.splitext(lines[-1])
                    filepath = os.path.abspath(f"{base_no_ext}.mkv")
                    log(f"[ETAPA 1 - GATA V{idx}] {os.path.basename(base_no_ext)} -> trimis la Subtitrare")
                    q_sub.put((url, filepath, False))
                else: log(f"[ETAPA 1 - EROARE V{idx}] Nu s-a putut citi titlul pentru {url}")
            else:
                log(f"[ETAPA 1 - VIDEO {idx}/{total}] Pornit: {url}")
                tmp_dir = os.environ.get("TMPDIR", os.path.expanduser("~"))
                tmp_f = os.path.join(tmp_dir, f"yt_vid_{os.getpid()}_{idx}_{random.randint(1000,9999)}.txt")
                filepath = ""
                for ck_label, ck_args in [("FIREFOX", ["--cookies-from-browser", firefox_cookie]), ("BRAVE", ["--cookies-from-browser", brave_cookie]), ("NORMAL (fără cookies)", [])]:
                    log(f"[ETAPA 1 - V{idx}] Încerc descărcarea prin {ck_label}…")
                    if stop_all.is_set(): break
                    if os.path.exists(tmp_f): os.remove(tmp_f)
                    p = subprocess.Popen([ytdlp_bin, "--no-warnings"] + ck_args + ["--no-playlist", "-k", "-f", "bv*+ba[format_id!*=drc]/bv*+ba/b", "--merge-output-format", "mkv", "--newline", "-o", out_template, "--print-to-file", "after_move:filepath", tmp_f, url], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
                    for line in p.stdout:
                        if stop_all.is_set(): p.kill(); break
                        if "Destination:" in line or "Merger" in line: log(f"[V{idx}] {line.strip()}")
                    p.wait()
                    if os.path.exists(tmp_f):
                        with open(tmp_f, "r", encoding="utf-8") as fp:
                            f_lines = [l.strip() for l in fp.read().splitlines() if l.strip()]
                        os.remove(tmp_f)
                        if f_lines and os.path.isfile(f_lines[-1]):
                            filepath = f_lines[-1]
                            break
                if filepath and os.path.isfile(filepath):
                    log(f"[ETAPA 1 - GATA V{idx}] {os.path.basename(filepath)} -> trimis la Subtitrare")
                    q_sub.put((url, filepath, True))
                else: log(f"[ETAPA 1 - EROARE V{idx}] Nu s-a putut descărca: {url}")
            q_video.task_done()
    def download_yt_sub_lang(v_url, base, safe_out_tpl, lang_code, fname):
        srt_target = f"{base}.{lang_code}.srt"
        sub_flags = ["--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", lang_code, "--convert-subs", "srt"]
        for label, extra in [("BRAVE", ["--cookies-from-browser", brave_cookie]), ("FIREFOX", ["--cookies-from-browser", firefox_cookie]), ("NORMAL", [])]:
            run_cmd([ytdlp_bin] + extra + sub_flags + ["-o", safe_out_tpl, v_url])
            found = find_srt_for_base(base, lang_code)
            if found:
                if found != srt_target: os.replace(found, srt_target)
                log(f"[ETAPA 2 - SUCCES {label} ({lang_code})] {fname}")
                return srt_target
        if socks_ports:
            tor_found = threading.Event()
            log(f"[ETAPA 2 - TOR PARALEL ({lang_code})] ({tor_jobs} fire pe porturile {socks_ports}, mod: {max_tor_tries}) pentru: {fname}")
            rand_seed, try_counter, counter_lock = random.randint(1000, 9999), 0, threading.Lock()
            limit_tries = None if max_tor_tries == "bucla" else int(max_tor_tries)
            def tor_attempt_worker():
                nonlocal try_counter
                while not stop_all.is_set() and not tor_found.is_set():
                    with counter_lock:
                        if limit_tries is not None and try_counter >= limit_tries: break
                        try_counter += 1; j = try_counter
                    if j % 10 == 0:
                        for b_cookie in (brave_cookie, firefox_cookie):
                            if tor_found.is_set(): break
                            run_cmd([ytdlp_bin, "--cookies-from-browser", b_cookie] + sub_flags + ["-o", safe_out_tpl, v_url])
                            found_r = find_srt_for_base(base, lang_code)
                            if found_r:
                                if found_r != srt_target: os.replace(found_r, srt_target)
                                tor_found.set(); log(f"   [SUCCES RETRY BRAVE/FIREFOX la pasul #{j}] {fname}"); return
                    port = socks_ports[(j - 1) % len(socks_ports)]
                    job_out, job_raw = f"{safe_out_tpl}_torjob_{j}", f"{base}_torjob_{j}"
                    log(f"   [TOR #{j} -> Port {port}] Pornit pentru: {fname}")
                    p = subprocess.Popen([ytdlp_bin, "--quiet", "--no-warnings", "--socket-timeout", "20", "--proxy", f"socks5://fir{rand_seed}_{j}:pass{j}@127.0.0.1:{port}"] + sub_flags + ["-o", job_out, v_url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    while p.poll() is None:
                        if tor_found.is_set() or stop_all.is_set(): p.kill(); break
                        time.sleep(0.1)
                    if not tor_found.is_set() and os.path.isfile(f"{job_raw}.{lang_code}.srt") and os.path.getsize(f"{job_raw}.{lang_code}.srt") > 0:
                        tor_found.set()
                        try: os.replace(f"{job_raw}.{lang_code}.srt", srt_target)
                        except Exception: pass
                        log(f"   [SUCCES TOR #{j} (Port {port})] Descărcat pentru: {fname}")
            t_threads = [threading.Thread(target=tor_attempt_worker, daemon=True) for _ in range(tor_jobs)]
            for t in t_threads: t.start()
            for t in t_threads: t.join()
        return find_srt_for_base(base, lang_code)

    def sub_worker():
        while not stop_all.is_set():
            item = q_sub.get()
            if item is None: q_sub.task_done(); break
            v_url, filepath, has_video = item
            base, _ = os.path.splitext(filepath)
            safe_out_tpl, vid_name = base.replace("%", "%%"), os.path.basename(filepath)

            existing_target = find_srt_for_base(base, sub_lang)
            if existing_target:
                clean_romanian_srt(existing_target, sub_lang)
                log(f"[ETAPA 2 - DEJA PE DISC ({sub_lang})] {os.path.basename(existing_target)}")
                with stats_lock: subs_ok_list.append(f"{os.path.basename(existing_target)} [{sub_lang}]")
                if dl_mode == "tot": q_cut.put((filepath, sub_lang, v_url))
                else: log(f"[FINALIZAT SUBTITRARE] {vid_name}")
                q_sub.task_done()
                continue

            existing_local_src = None
            for cand_fn in os.listdir(os.path.dirname(base) or "."):
                if cand_fn.startswith(os.path.basename(base) + ".") and cand_fn.endswith(".srt") and "_torjob_" not in cand_fn:
                    full_c = os.path.join(os.path.dirname(base) or ".", cand_fn)
                    if os.path.getsize(full_c) > 0:
                        existing_local_src = full_c; break

            if existing_local_src and fallback_ai == "da":
                src_c = os.path.splitext(os.path.splitext(existing_local_src)[0])[1].lstrip(".") or "en"
                log(f"[ETAPA 2 - GĂSIT LOCAL] Se traduce direct fișierul existent: {os.path.basename(existing_local_src)} -> {sub_lang}")
                if translate_srt_file(existing_local_src, f"{base}.{sub_lang}.srt", sub_lang, tr_mode, src_c):
                    final_srt, final_lang = f"{base}.{sub_lang}.srt", sub_lang
                    clean_romanian_srt(final_srt, final_lang)
                    with stats_lock: subs_ok_list.append(f"{os.path.basename(final_srt)} [{final_lang}]")
                    if dl_mode == "tot": q_cut.put((filepath, final_lang, v_url))
                    else: log(f"[FINALIZAT SUBTITRARE] {vid_name}")
                    q_sub.task_done()
                    continue
            log(f"[ETAPA 2 - SUBTITRARE] Verificare limbi pentru: {vid_name}")
            manual_l, auto_l = get_available_subs(ytdlp_bin, brave_cookie, v_url)
            orig_lang = pick_target_lang(manual_l, auto_l, "auto")
            if orig_lang and orig_lang.split("-")[0].lower() != sub_lang.split("-")[0].lower():
                if not find_srt_for_base(base, orig_lang):
                    log(f"[SUBTITRARE ORIGINALĂ] Se descarcă și varianta originală ({orig_lang})...")
                    download_yt_sub_lang(v_url, base, safe_out_tpl, orig_lang, f"{os.path.basename(base)}.{orig_lang}.srt")

            chosen_lang = pick_target_lang(manual_l, auto_l, sub_lang)
            final_srt, final_lang = None, chosen_lang
            if chosen_lang:
                final_srt = download_yt_sub_lang(v_url, base, safe_out_tpl, chosen_lang, f"{os.path.basename(base)}.{chosen_lang}.srt")
            elif fallback_ai == "da":
                src_lang = pick_target_lang(manual_l, auto_l, "auto")
                if src_lang:
                    log(f"[REZERVĂ TRADUCERE] Se descarcă '{src_lang}' și se traduce în '{sub_lang}'…")
                    src_srt = download_yt_sub_lang(v_url, base, safe_out_tpl, src_lang, f"{os.path.basename(base)}.{src_lang}.srt")
                    if src_srt and translate_srt_file(src_srt, f"{base}.{sub_lang}.srt", sub_lang, tr_mode, src_lang):
                        final_srt, final_lang = f"{base}.{sub_lang}.srt", sub_lang
                else:
                    log("[REZERVĂ WHISPER] YouTube nu are subtitrări. Se generează local cu Whisper…")
                    orig_srt = generate_whisper_srt(ytdlp_bin, brave_cookie, v_url, filepath if has_video else None, base, w_model)
                    if orig_srt:
                        det_code = os.path.splitext(os.path.splitext(orig_srt)[0])[1].lstrip(".") or "en"
                        if det_code == sub_lang: final_srt, final_lang = orig_srt, det_code
                        elif translate_srt_file(orig_srt, f"{base}.{sub_lang}.srt", sub_lang, tr_mode, det_code):
                            final_srt, final_lang = f"{base}.{sub_lang}.srt", sub_lang
            if final_srt and os.path.isfile(final_srt):
                clean_romanian_srt(final_srt, final_lang)
                with stats_lock: subs_ok_list.append(f"{os.path.basename(final_srt)} [{final_lang}]")
            else:
                log(f"[ATENȚIE] Nu s-a putut obține subtitrarea pentru: {vid_name}")
                with stats_lock: no_subs_list.append(vid_name)
            if dl_mode == "tot": q_cut.put((filepath, final_lang if final_srt else None, v_url))
            else: log(f"[FINALIZAT SUBTITRARE] {vid_name}")
            q_sub.task_done()

    def cut_worker():
        while not stop_all.is_set():
            item = q_cut.get()
            if item is None: q_cut.task_done(); break
            filepath, lang_used, v_url = item
            base, ext = os.path.splitext(filepath)
            fname = os.path.basename(filepath)
            srt_final = f"{base}.{lang_used}.srt" if lang_used else None
            has_srt = srt_final and os.path.isfile(srt_final) and os.path.getsize(srt_final) > 0
            temp_out = f"{base}_temp{ext}"

            drc_tracks = []
            if audio_mode in ("drc-server", "drc-local", "toate"):
                drc_tracks = download_extra_audio_drc(ytdlp_bin, brave_cookie, v_url, base)
                folder_c, pref_c = os.path.dirname(base), os.path.basename(base) + ".drc_"
                if os.path.isdir(folder_c):
                    for fn_c in sorted(os.listdir(folder_c)):
                        full_c = os.path.join(folder_c, fn_c)
                        if fn_c.startswith(pref_c) and full_c not in drc_tracks and os.path.getsize(full_c) > 0:
                            drc_tracks.append(full_c)

            if audio_mode == "original" or (audio_mode == "drc-server" and not drc_tracks):
                if has_srt:
                    iso_lang = ISO_639_2.get(lang_used.split("-")[0].lower(), "und")
                    ff_cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath, "-i", srt_final, "-c", "copy", "-map", "0:v", "-map", "0:a", "-metadata:s:a:0", "title=1. Audio Original", "-map", "1:0", "-metadata:s:s:0", f"language={iso_lang}", temp_out]
                    log(f"[ETAPA 3 - INTEGRARE (Audio Original + sub {lang_used})] {fname}")
                    if subprocess.run(ff_cmd).returncode == 0 and os.path.isfile(temp_out): os.replace(temp_out, filepath)
                else:
                    log(f"[ETAPA 3 - AUDIO ORIGINAL] {fname}")
            elif audio_mode == "drc-server" and drc_tracks:
                ff_cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath, "-i", drc_tracks[0]]
                if has_srt: ff_cmd.extend(["-i", srt_final])
                ff_cmd.extend(["-c", "copy", "-map", "0:v", "-map", "0:a", "-metadata:s:a:0", "title=1. Audio Original", "-map", "1:a:0", "-metadata:s:a:1", "title=2. Volum Stabil (YouTube DRC)"])
                if has_srt:
                    iso_lang = ISO_639_2.get(lang_used.split("-")[0].lower(), "und")
                    ff_cmd.extend(["-map", "2:0", "-metadata:s:s:0", f"language={iso_lang}"])
                ff_cmd.append(temp_out)
                log(f"[ETAPA 3 - INTEGRARE (Original + DRC YouTube{f' + sub {lang_used}' if has_srt else ''})] {fname}")
                if subprocess.run(ff_cmd).returncode == 0 and os.path.isfile(temp_out): os.replace(temp_out, filepath)
            elif audio_mode == "drc-local":
                if drc_tracks:
                    ff_cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath, "-i", drc_tracks[0]]
                    if has_srt: ff_cmd.extend(["-i", srt_final])
                    ff_cmd.extend(["-c", "copy", "-map", "0:v", "-map", "0:a", "-metadata:s:a:0", "title=1. Audio Original", "-map", "1:a:0", "-metadata:s:a:1", "title=2. Volum Stabil (YouTube DRC)"])
                    if has_srt:
                        iso_lang = ISO_639_2.get(lang_used.split("-")[0].lower(), "und")
                        ff_cmd.extend(["-map", "2:0", "-metadata:s:s:0", f"language={iso_lang}"])
                    ff_cmd.append(temp_out)
                else:
                    ff_cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath]
                    if has_srt: ff_cmd.extend(["-i", srt_final])
                    ff_cmd.extend(["-filter_complex", "[0:a]highpass=f=60,acompressor=threshold=-22dB:ratio=3:attack=15:release=300:knee=6,dynaudnorm=f=300:g=31:p=0.90:m=10:b=1,alimiter=limit=-1.5dB[drc]", "-map", "0:v", "-map", "0:a", "-c:a:0", "copy", "-metadata:s:a:0", "title=1. Audio Original", "-map", "[drc]", "-c:a:1", "flac", "-metadata:s:a:1", "title=2. Volum Stabil (Generat Local)", "-c:v", "copy"])
                    if has_srt:
                        iso_lang = ISO_639_2.get(lang_used.split("-")[0].lower(), "und")
                        ff_cmd.extend(["-map", "1:0", "-c:s", "copy", "-metadata:s:s:0", f"language={iso_lang}"])
                    ff_cmd.append(temp_out)
                log(f"[ETAPA 3 - INTEGRARE (Original + Volum Stabil{f' + sub {lang_used}' if has_srt else ''})] {fname}")
                if subprocess.run(ff_cmd).returncode == 0 and os.path.isfile(temp_out): os.replace(temp_out, filepath)
            else:
                if drc_tracks:
                    ff_cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath, "-i", drc_tracks[0]]
                    if has_srt: ff_cmd.extend(["-i", srt_final])
                    ff_cmd.extend(["-filter_complex", "[0:a]highpass=f=100,lowpass=f=10000,equalizer=f=250:t=q:w=1.5:g=-3,equalizer=f=2800:t=q:w=1.2:g=5,equalizer=f=5500:t=q:w=1.5:g=2.5,acompressor=threshold=-20dB:ratio=3:attack=10:release=200:knee=6,dynaudnorm=f=250:g=25:p=0.90:m=10:b=1,alimiter=limit=-1.5dB[boost]", "-map", "0:v", "-map", "0:a", "-c:a:0", "copy", "-metadata:s:a:0", "title=1. Audio Original", "-map", "1:a:0", "-c:a:1", "copy", "-metadata:s:a:1", "title=2. Volum Stabil (YouTube DRC)", "-map", "[boost]", "-c:a:2", "flac", "-metadata:s:a:2", "title=3. Boost Vocal (Claritate Voce)", "-c:v", "copy"])
                    if has_srt:
                        iso_lang = ISO_639_2.get(lang_used.split("-")[0].lower(), "und")
                        ff_cmd.extend(["-map", "2:0", "-c:s", "copy", "-metadata:s:s:0", f"language={iso_lang}"])
                    ff_cmd.append(temp_out)
                else:
                    ff_cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath]
                    if has_srt: ff_cmd.extend(["-i", srt_final])
                    ff_cmd.extend(["-filter_complex", "[0:a]highpass=f=60,acompressor=threshold=-22dB:ratio=3:attack=15:release=300:knee=6,dynaudnorm=f=300:g=31:p=0.90:m=10:b=1,alimiter=limit=-1.5dB[drc];[0:a]highpass=f=100,lowpass=f=10000,equalizer=f=250:t=q:w=1.5:g=-3,equalizer=f=2800:t=q:w=1.2:g=5,equalizer=f=5500:t=q:w=1.5:g=2.5,acompressor=threshold=-20dB:ratio=3:attack=10:release=200:knee=6,dynaudnorm=f=250:g=25:p=0.90:m=10:b=1,alimiter=limit=-1.5dB[boost]", "-map", "0:v", "-map", "0:a", "-c:a:0", "copy", "-metadata:s:a:0", "title=1. Audio Original", "-map", "[drc]", "-c:a:1", "flac", "-metadata:s:a:1", "title=2. Volum Stabil (Generat Local)", "-map", "[boost]", "-c:a:2", "flac", "-metadata:s:a:2", "title=3. Boost Vocal (Claritate Voce)", "-c:v", "copy"])
                    if has_srt:
                        iso_lang = ISO_639_2.get(lang_used.split("-")[0].lower(), "und")
                        ff_cmd.extend(["-map", "1:0", "-c:s", "copy", "-metadata:s:s:0", f"language={iso_lang}"])
                    ff_cmd.append(temp_out)
                log(f"[ETAPA 3 - INTEGRARE 3 PISTE AUDIO (Original + DRC + Boost{f' + sub {lang_used}' if has_srt else ''})] {fname}")
                if subprocess.run(ff_cmd).returncode == 0 and os.path.isfile(temp_out):
                    os.replace(temp_out, filepath)
                    log(f"[ETAPA 3 - EXPORT PISTE AUDIO] Se salvează pistele separate pe disc pentru {fname}…")
                    for a_idx, a_label in [(0, "1. Audio Original"), (1, "2. Volum Stabil (DRC)"), (2, "3. Boost Vocal")]:
                        codec_a = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", f"a:{a_idx}", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", filepath], text=True).strip()
                        a_ext = "flac" if codec_a == "flac" else ("opus" if codec_a == "opus" else ("ogg" if codec_a == "vorbis" else "m4a"))
                        subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", filepath, "-map", f"0:a:{a_idx}", "-c", "copy", f"{base} - {a_label}.{a_ext}"])

            size = os.path.getsize(filepath)
            if size <= mb * 1024 * 1024: log(f"[FINALIZAT] {fname} (sub {mb} MB)")
            else:
                dur = int(float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", filepath], text=True).strip()))
                seg_time = max(1, int(dur * mb / (size / 1048576)))
                log(f"[ETAPA 3 - TĂIERE] {fname} -> bucăți de ~{mb} MB (~{seg_time}s)")
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", filepath, "-c", "copy", "-map", "0", "-f", "segment", "-segment_time", str(seg_time), "-reset_timestamps", "1", f"{base}_part_%03d{ext}"])
                log(f"[FINALIZAT] {fname} (tăiat)")

            parent_dir = os.path.dirname(filepath)
            base_prefix = os.path.basename(base)
            aux_dir = f"{base} - Fisiere"
            moved_cnt, del_cnt = 0, 0
            if os.path.isdir(parent_dir):
                for fn_item in os.listdir(parent_dir):
                    full_item = os.path.join(parent_dir, fn_item)
                    if not os.path.isfile(full_item):
                        continue
                    if fn_item.startswith(base_prefix) and not fn_item.lower().endswith(".mkv"):
                        if keep_aux:
                            os.makedirs(aux_dir, exist_ok=True)
                            os.replace(full_item, os.path.join(aux_dir, fn_item))
                            moved_cnt += 1
                        else:
                            os.remove(full_item)
                            del_cnt += 1
            if moved_cnt > 0:
                log(f"[ETAPA 3 - ORGANIZARE] Mutat {moved_cnt} fișiere auxiliare în '{os.path.basename(aux_dir)}/'")
            elif del_cnt > 0:
                log(f"[ETAPA 3 - CURĂȚARE] Șters {del_cnt} fișiere auxiliare (păstrat doar .mkv)")
            q_cut.task_done()

    t_videos = [threading.Thread(target=video_worker, daemon=True) for _ in range(video_jobs)]
    t_sub, t_cut = threading.Thread(target=sub_worker, daemon=True), threading.Thread(target=cut_worker, daemon=True)
    for t in t_videos: t.start()
    t_sub.start(); t_cut.start()
    for t in t_videos: t.join()
    q_sub.put(None); t_sub.join()
    q_cut.put(None); t_cut.join()
    print("\n============================================================")
    print("                    SUMAR FINAL EXECUȚIE")
    print("============================================================")
    print(f"  Subtitrări obținute: {len(subs_ok_list)}")
    for ok_item in subs_ok_list: print(f"    + {ok_item}")
    if no_subs_list:
        print(f"  Fără subtitrare ({len(no_subs_list)}):")
        for item in no_subs_list: print(f"    - {item}")
    print("============================================================")
    log("=== TOATE ETAPELE AU FOST FINALIZATE! ===")

if __name__ == "__main__":
    main()
