# manifest_generator.py
import os, sys, re, time, hashlib, json, base64
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization

if os.name == "nt":
    os.system("")  # Enable ANSI escape sequences in Windows terminal

class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    RED     = "\033[91m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    BLUE    = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN    = "\033[96m"
    GRAY    = "\033[90m"

KEYS_DIR = r"F:\Gaming\Dev\Godot\Requirements\WindowsExport\keys"
PRIV_KEY_PATH = os.path.join(KEYS_DIR, "ed25519_private.pem")
PUB_KEY_PATH = os.path.join(KEYS_DIR, "ed25519_public.pem")

GIT_LFS_POINTER_HEADER = b"version https://git-lfs.github.com/spec/v1"
BUFFER_CHUNK_SIZE = 64 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_UPDATE_FILE_BYTES = 250 * 1024 * 1024

BUILD_DIR = os.path.abspath("dist\\AstroBasics")
OUTPUT_FILE = os.path.join(BUILD_DIR, "manifest.json")

# Synchronized with z_updater.py PROTECTED_DIRS / PROTECTED_FILES + build exclusions
EXCLUDE_DIRS = {
    'update_cache', 'autosave', 'analysis_export', 'created chart exports',
    '_internal/bak/', 'bak', 'saves', '__pycache__', 'pyqtgraph',
    'my_plugins_z', 'my_plugins', 'ephe', '_delete_me', '.venv', 'venv',
    '.git', 'node_modules', 'build', 'dist', '.vscode', '.idea'
}
EXCLUDE_FILES = {
    'manifest.json', 'education_weights_config.json', 'csi_weights_prefs.json',
    'life_curve_prefs.json', 'muhurta_advanced_prefs.json', 'de440s.bin',
    'debug.txt', 'debug_updater.txt', 'custom_astro_rules.db', '.just_updated',
    'astro_tabs_session.json', 'life_activity_module.pyd',
    'custom_astro_rules.db-shm', 'custom_astro_rules.db-wal',
    'icon.ico', 'astro_settings.json', 'custom_vargas.json',
    'apply_update.bat', 'apply_update.sh', 'licence.txt', 'license.txt',
    '__init__.py', '.hash_cache.json', 'unins000.exe', 'unins000.dat',
    'custom_astro_rules.json', 'voting_info.py', 'updates_info.py',
    'installer_splash.gif', 'updater_config.json', 'chart_cache_index.json',
    'rating.json', 'vault_recovery.bin', 'launch_crash.log', 'pip_settings.json'
}
EXCLUDE_EXTENSIONS = ('.pyc', '.pyi', '.c', '.bak', '.delete_me', '.tmp')
STRICT_BINARY_EXTENSIONS = (
    '.exe', '.dll', '.pyd', '.so', '.dylib', '.zip', '.tar', '.gz',
    '.png', '.jpg', '.jpeg', '.ico', '.sqlite', '.db', '.bin', '.dat'
)
CRITICAL_REQUIRED_FILES = {'astrobasics.exe'}
SEMVER_PATTERN = re.compile(r'^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$')


def get_or_generate_private_key():
    """Loads existing Ed25519 key pair or creates a new pair if missing."""
    os.makedirs(KEYS_DIR, exist_ok=True)
    if os.path.exists(PRIV_KEY_PATH):
        with open(PRIV_KEY_PATH, "rb") as f:
            priv = serialization.load_pem_private_key(f.read(), password=None)
        if not isinstance(priv, ed25519.Ed25519PrivateKey):
            raise TypeError("Private key is not an Ed25519PrivateKey.")
        return priv

    print(f"{C.YELLOW}[+] Key pair not found in '{KEYS_DIR}'. Generating new Ed25519 key pair...{C.RESET}")
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    priv_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
    pub_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    with open(PRIV_KEY_PATH, "wb") as f:
        f.write(priv_bytes)
    with open(PUB_KEY_PATH, "wb") as f:
        f.write(pub_bytes)
    print(f"{C.GREEN}[+] Keys saved to:\n    {C.CYAN}Private:{C.RESET} {PRIV_KEY_PATH}\n    {C.CYAN}Public:{C.RESET}  {PUB_KEY_PATH}")
    return private_key


def sign_and_verify_manifest(manifest_data):
    """Signs canonical JSON and performs mandatory cryptographic self-verification."""
    private_key = get_or_generate_private_key()
    manifest_data.pop("signature", None)
    canonical_bytes = json.dumps(manifest_data, sort_keys=True).encode('utf-8')
    sig = private_key.sign(canonical_bytes)
    sig_b64 = base64.b64encode(sig).decode('utf-8')

    # Mandatory self-verification against public key (both disk and PEM)
    public_key = private_key.public_key()
    if os.path.exists(PUB_KEY_PATH):
        with open(PUB_KEY_PATH, "rb") as f:
            disk_pub = serialization.load_pem_public_key(f.read())
        if not isinstance(disk_pub, ed25519.Ed25519PublicKey):
            raise TypeError("Public key on disk is not Ed25519PublicKey.")
        disk_pub.verify(base64.b64decode(sig_b64), canonical_bytes)
    public_key.verify(base64.b64decode(sig_b64), canonical_bytes)

    manifest_data["signature"] = sig_b64
    return manifest_data


def get_file_hash(filepath):
    """100% identical hash logic to z_updater.py (LFS-aware, binary-safe, LF-normalized text)."""
    if not os.path.isfile(filepath):
        return None
    hasher = hashlib.sha256()
    lower_path = filepath.lower()
    is_strict_binary = lower_path.endswith(STRICT_BINARY_EXTENSIONS)
    try:
        fsize = os.path.getsize(filepath)
        with open(filepath, 'rb') as f:
            header_sample = f.read(1024)
            f.seek(0)
            if header_sample.startswith(GIT_LFS_POINTER_HEADER):
                for chunk in iter(lambda: f.read(BUFFER_CHUNK_SIZE), b''):
                    hasher.update(chunk)
                return hasher.hexdigest()
            if is_strict_binary or b'\x00' in header_sample or fsize > 4 * 1024 * 1024:
                for chunk in iter(lambda: f.read(BUFFER_CHUNK_SIZE), b''):
                    hasher.update(chunk)
            else:
                raw_data = f.read()
                normalized = raw_data.replace(b'\r\n', b'\n').replace(b'\r', b'\n').rstrip()
                hasher.update(normalized)
    except Exception as e:
        raise RuntimeError(f"Failed calculating hash for '{filepath}': {e}") from e
    return hasher.hexdigest()


def build_manifest():
    base_dir = BUILD_DIR
    if not os.path.isdir(base_dir):
        raise FileNotFoundError(f"Build directory '{base_dir}' does not exist. Run PyInstaller first!")

    print(f"{C.BOLD}{C.CYAN}=== AstroBasics Manifest Generator ==={C.RESET}")
    version = input(f"{C.BOLD}Enter the new version number (e.g., 1.0.0): {C.RESET}").strip()
    if not version or not SEMVER_PATTERN.match(version):
        raise ValueError(f"Invalid semantic version '{version}'. Must match X.Y.Z or X.Y.Z-tag.")

    # Enforce monotonic timestamp across both dist/manifest.json and persistent KEYS_DIR/manifest_state.json
    state_file = os.path.join(KEYS_DIR, "manifest_state.json")
    prev_timestamp = 0
    for ts_source in (OUTPUT_FILE, state_file):
        if os.path.exists(ts_source):
            try:
                with open(ts_source, 'r', encoding='utf-8') as f_old:
                    old_data = json.load(f_old)
                    prev_timestamp = max(prev_timestamp, int(old_data.get("timestamp") or old_data.get("last_manifest_timestamp") or 0))
            except Exception:
                pass
    now_ts = max(int(time.time()), prev_timestamp + 1)

    var_name = "v" + version.replace(".", "_").replace("-", "_")
    changelog = "Bug fixes and performance improvements."
    try:
        import updates_info
        if hasattr(updates_info, var_name):
            changelog = getattr(updates_info, var_name).strip()
            print(f"\n{C.GREEN}[+] Loaded changelog from updates_info.py ({C.BOLD}{var_name}{C.RESET}{C.GREEN}){C.RESET}")
        else:
            print(f"\n{C.YELLOW}[-] Variable '{var_name}' not found in updates_info.py. Using default changelog.{C.RESET}")
    except ImportError:
        print(f"\n{C.YELLOW}[-] updates_info.py not found. Using default changelog.{C.RESET}")

    manifest = {
        "version": version,
        "timestamp": now_ts,
        "changelog": changelog,
        "files": {},
        "file_sizes": {}
    }

    try:
        import voting_info
        v_data = getattr(voting_info, "ACTIVE_POLL", None)
        if not v_data and hasattr(voting_info, var_name):
            v_data = getattr(voting_info, var_name)
        if v_data and isinstance(v_data, dict):
            manifest["voting"] = {
                "id": v_data.get("id", f"poll_{var_name}"),
                "title": v_data.get("title", "Please cast your vote:"),
                "options": v_data.get("options", {"1": "Yes", "2": "No"})
            }
            print(f"{C.MAGENTA}[+] Active Voting Module [{C.BOLD}{manifest['voting']['id']}{C.RESET}{C.MAGENTA}] included.{C.RESET}")
    except ImportError:
        pass

    from pathlib import PurePosixPath

    # Parse .gitignore rules relative to base_dir while ignoring root build-folder rules (dist/, build/)
    build_root_names = {"dist", "build", "dist/*", "build/*", "dist/**", "build/**"}
    gitignore_rules = []
    for gi_candidate in (os.path.join(os.path.abspath("."), ".gitignore"), os.path.join(base_dir, ".gitignore")):
        if os.path.isfile(gi_candidate):
            with open(gi_candidate, "r", encoding="utf-8", errors="ignore") as f_gi:
                for raw_line in f_gi:
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    negated = line.startswith("!")
                    if negated:
                        line = line[1:].strip()
                    dir_only = line.endswith("/")
                    clean_pat = line.strip("/")
                    if not clean_pat or clean_pat.lower() in build_root_names:
                        continue
                    gitignore_rules.append((negated, dir_only, clean_pat))

    def _is_gitignored(rel_unix_path, basename):
        ignored = False
        posix_path = PurePosixPath(rel_unix_path)
        parent_parts = rel_unix_path.split("/")[:-1]
        for negated, dir_only, pat in gitignore_rules:
            matched = False
            if dir_only:
                matched = any(PurePosixPath(part).match(pat) for part in parent_parts)
            elif "/" in pat:
                matched = posix_path.match(pat)
            else:
                matched = posix_path.match(pat) or PurePosixPath(basename).match(pat)
            if matched:
                ignored = not negated
        return ignored

    stats = {"c_binaries": 0, "raw_python": 0, "other": 0, "gitignored_skipped": 0, "gitignored_kept": 0}
    gitignored_candidates = []
    print(f"\n{C.CYAN}Scanning files...{C.RESET}")
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for file in files:
            if file in EXCLUDE_FILES or file.endswith(EXCLUDE_EXTENSIONS):
                continue

            filepath = os.path.join(root, file)
            rel_path = os.path.relpath(filepath, base_dir).replace("\\", "/")

            # Path safety self-check
            if rel_path.startswith("..") or os.path.isabs(rel_path):
                raise ValueError(f"Unsafe relative path detected: '{rel_path}'")

            fsize = os.path.getsize(filepath)
            if fsize > MAX_UPDATE_FILE_BYTES:
                raise ValueError(f"File '{rel_path}' ({fsize} bytes) exceeds updater limit ({MAX_UPDATE_FILE_BYTES} bytes).")

            fhash = get_file_hash(filepath)
            if not fhash or len(fhash) != 64:
                raise RuntimeError(f"Mandatory SHA-256 hash failed for '{rel_path}'.")

            if file.endswith((".pyd", ".so", ".dll")):
                file_cat = "c_binaries"
            elif file.endswith(".py"):
                file_cat = "raw_python"
            else:
                file_cat = "other"
            stats[file_cat] += 1

            manifest["files"][rel_path] = fhash
            manifest["file_sizes"][rel_path] = fsize

            if _is_gitignored(rel_path, file):
                gitignored_candidates.append((rel_path, file_cat))
                print(f"{C.BOLD}{C.RED}   [!] WARNING (.gitignore match - will NOT upload to GitHub -> causes HTTP 404): {rel_path}{C.RESET}")

    if gitignored_candidates:
        print(f"\n{C.BOLD}{C.RED}[!] Found {len(gitignored_candidates)} file(s) ignored by .gitignore that would fail with HTTP 404 on GitHub.{C.RESET}")
        skip_choice = input(f"{C.BOLD}{C.YELLOW}Skip these .gitignore-matched file(s) from manifest to maintain GitHub/manifest integrity? [Y/n]: {C.RESET}").strip().lower()
        if skip_choice in ("", "y", "yes"):
            for rel_path, file_cat in gitignored_candidates:
                manifest["files"].pop(rel_path, None)
                manifest["file_sizes"].pop(rel_path, None)
                stats[file_cat] -= 1
                stats["gitignored_skipped"] += 1
            print(f"{C.GREEN}[+] Skipped {stats['gitignored_skipped']} .gitignore-matched file(s) from manifest.{C.RESET}")
        else:
            stats["gitignored_kept"] = len(gitignored_candidates)
            print(f"{C.BOLD}{C.RED}[!] Kept {stats['gitignored_kept']} .gitignore-matched file(s) in manifest. Force-add them to Git (git add -f) or updater will fail with 404.{C.RESET}")

    # Mandatory integrity gates before signing
    if not manifest["files"] or len(manifest["files"]) != len(manifest["file_sizes"]):
        raise RuntimeError("Manifest integrity failure: empty file list or mismatched file_sizes.")

    tracked_basenames = {os.path.basename(p).lower() for p in manifest["files"]}
    missing_critical = CRITICAL_REQUIRED_FILES - tracked_basenames
    if missing_critical:
        raise RuntimeError(f"Manifest integrity failure: missing mandatory critical file(s): {sorted(missing_critical)}")

    manifest = sign_and_verify_manifest(manifest)

    serialized = json.dumps(manifest, indent=4)
    encoded_size = len(serialized.encode('utf-8'))
    if encoded_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"Generated manifest ({encoded_size} bytes) exceeds MAX_MANIFEST_BYTES ({MAX_MANIFEST_BYTES} bytes).")

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write(serialized)

    os.makedirs(KEYS_DIR, exist_ok=True)
    with open(state_file, 'w', encoding='utf-8') as f_state:
        json.dump({"last_manifest_timestamp": now_ts, "last_version": version}, f_state, indent=4)

    print(f"\n{C.BOLD}{C.GREEN}Success! Generated, Verified & Digitally Signed {OUTPUT_FILE}{C.RESET} {C.CYAN}(v{version}, ts={now_ts}, {encoded_size} bytes){C.RESET}")
    print(f"{C.GRAY}{'-' * 45}{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}[*] BUILD SECURITY AUDIT:{C.RESET}")
    print(f"   Native C-Binaries (.pyd/.so/.dll): {C.GREEN}{stats['c_binaries']}{C.RESET}")
    print(f"   Raw Python Scripts (.py):          {C.RED if stats['raw_python'] else C.GREEN}{stats['raw_python']}{C.RESET}")
    print(f"   Other Assets/Data:                 {C.BLUE}{stats['other']}{C.RESET}")
    if stats["gitignored_skipped"]:
        print(f"   {C.YELLOW}.gitignore matches skipped:        {stats['gitignored_skipped']}{C.RESET}")
    if stats["gitignored_kept"]:
        print(f"   {C.BOLD}{C.RED}.gitignore matches kept (404 risk):{stats['gitignored_kept']}{C.RESET}")
    print(f"{C.GRAY}{'-' * 45}{C.RESET}")
    if stats["raw_python"] > 0:
        print(f"\n{C.BOLD}{C.RED}[!] WARNING: Raw .py files detected in the build directory!{C.RESET}")
        print(f"{C.RED}    Ensure these aren't sensitive source code files.{C.RESET}")
    print(f"\n{C.BOLD}Total Files tracked:{C.RESET} {C.GREEN}{len(manifest['files'])}{C.RESET}")
    print(f"{C.CYAN}Upload this directory to GitHub to push the update live.{C.RESET}")


def rotate_signing_keys():
    """Archives the current Ed25519 keypair with a timestamp and generates a new keypair."""
    os.makedirs(KEYS_DIR, exist_ok=True)
    ts_tag = time.strftime("%Y%m%d_%H%M%S")
    old_pub_pem = ""
    if os.path.exists(PUB_KEY_PATH):
        with open(PUB_KEY_PATH, "r", encoding="utf-8") as f_old_pub:
            old_pub_pem = f_old_pub.read().strip()
        os.replace(PUB_KEY_PATH, os.path.join(KEYS_DIR, f"ed25519_public_{ts_tag}.pem.bak"))
    if os.path.exists(PRIV_KEY_PATH):
        os.replace(PRIV_KEY_PATH, os.path.join(KEYS_DIR, f"ed25519_private_{ts_tag}.pem.bak"))

    get_or_generate_private_key()
    with open(PUB_KEY_PATH, "r", encoding="utf-8") as f_new_pub:
        new_pub_pem = f_new_pub.read().strip()

    print(f"\n{C.BOLD}{C.GREEN}=== Ed25519 Key Rotation Complete ==={C.RESET}")
    print(f"{C.CYAN}1. Put the NEW public key into z_updater.py -> SECONDARY_PUBLIC_KEY_PEM (transitional release signed with OLD key):{C.RESET}")
    print(f"{C.YELLOW}{new_pub_pem}{C.RESET}")
    if old_pub_pem:
        print(f"\n{C.CYAN}2. Keep the OLD public key in z_updater.py -> PUBLIC_KEY_PEM during the transitional release:{C.RESET}")
        print(f"{C.GRAY}{old_pub_pem}{C.RESET}")
    print(f"\n{C.CYAN}3. Once users have updated to the transitional release, move the NEW key to PUBLIC_KEY_PEM and sign future releases with the NEW private key.{C.RESET}")


if __name__ == "__main__":
    try:
        if "--rotate-key" in sys.argv:
            rotate_signing_keys()
        else:
            build_manifest()
    except Exception as exc:
        print(f"\n{C.BOLD}{C.RED}[FATAL ERROR] Manifest generation aborted: {exc}{C.RESET}", file=sys.stderr)
        sys.exit(1)