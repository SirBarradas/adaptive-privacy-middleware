"""Fase 6: acesso directo ao backend vs. através do middleware.

Arranca o backend e o middleware para cada volume de registos, por isso não é
preciso iniciá-los à mão. Executar a partir da raiz do repositório:
    python benchmarks/benchmark.py --rapido     (ensaio curto)
    python benchmarks/benchmark.py              (medição completa)
"""
import argparse, asyncio, csv, json, os, random, secrets, socket, subprocess, sys
import threading, time, urllib.request
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import psutil

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv
from middleware.entropia import entropia_resposta, entropia_total   # H(X) do projeto
from middleware.metricas import tamanho_json_bytes                  # S do projeto
from scripts.gerar_token import gerar_token

PORTA_BACKEND, PORTA_MIDDLEWARE = 8101, 8100

try:
    import httpx
except ImportError:      # alternativa só com a biblioteca padrão
    httpx = None


class Client:
    def __init__(self, concurrency):
        self.c = None
        if httpx:
            lim = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
            self.c = httpx.AsyncClient(limits=lim, timeout=30, trust_env=False)
        else:
            from concurrent.futures import ThreadPoolExecutor
            self.pool = ThreadPoolExecutor(concurrency)
            self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _sync(self, url, headers):
        with self.opener.open(urllib.request.Request(url, headers=headers), timeout=30) as r:
            return r.status, r.read()

    async def get(self, url, headers):
        headers = {**headers, "Accept-Encoding": "identity"}   # mede bytes sem compressão
        if self.c:
            r = await self.c.get(url, headers=headers)
            return r.status_code, r.content
        return await asyncio.get_running_loop().run_in_executor(self.pool, self._sync, url, headers)

    async def close(self):
        if self.c:
            await self.c.aclose()
        else:
            self.pool.shutdown()


async def load(client, url, headers, total, concurrency):
    """Carga em ciclo fechado: cada worker só envia depois de receber a resposta."""
    pending = iter(range(total))
    out = []

    async def worker():
        for _ in pending:
            t0 = time.perf_counter()
            try:
                status, body = await client.get(url, headers)
                ok, size = 200 <= status < 300, len(body)
            except Exception:
                ok, size = False, 0
            out.append(((time.perf_counter() - t0) * 1000, ok, size))

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return out


class Monitor(threading.Thread):
    """CPU (tempo de CPU / tempo real; 100% = 1 núcleo) e memória RSS do middleware."""
    def __init__(self, pid):
        super().__init__(daemon=True)
        self.root = psutil.Process(pid)
        self.done = threading.Event()
        self.rss = []

    def procs(self):
        return [self.root, *self.root.children(recursive=True)]

    def cpu_seconds(self):
        return sum(sum(p.cpu_times()[:2]) for p in self.procs())

    def sample(self):
        self.rss.append(sum(p.memory_info().rss for p in self.procs()) / 2**20)

    def run(self):
        self.c0, self.t0 = self.cpu_seconds(), time.perf_counter()
        self.sample()
        while not self.done.wait(0.1):
            self.sample()

    def stop(self):
        self.done.set()
        self.join()
        cpu = 100 * (self.cpu_seconds() - self.c0) / (time.perf_counter() - self.t0)
        return cpu, float(np.mean(self.rss)), max(self.rss)


def porta_aberta(porta):
    with socket.socket() as sk:
        sk.settimeout(0.5)
        return sk.connect_ex(("127.0.0.1", porta)) == 0


def terminar_arvore(proc):
    """Termina o processo e os filhos (no Windows, o python.exe do .venv cria um filho)."""
    try:
        pai = psutil.Process(proc.pid)
        processos = pai.children(recursive=True) + [pai]
    except psutil.NoSuchProcess:
        return
    for p in processos:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    _, vivos = psutil.wait_procs(processos, timeout=15)
    for p in vivos:
        p.kill()
    psutil.wait_procs(vivos, timeout=5)


@contextmanager
def servidor(modulo, porta, env):
    """Arranca `python -m modulo`, espera pela porta e termina no fim."""
    if porta_aberta(porta):
        raise SystemExit(f"A porta {porta} já está ocupada.")
    proc = subprocess.Popen([sys.executable, "-m", modulo], cwd=RAIZ, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        limite = time.time() + 120
        while not porta_aberta(porta):
            if proc.poll() is not None or time.time() > limite:
                raise SystemExit(f"{modulo} não arrancou. Teste: python -m {modulo}")
            time.sleep(0.2)
        yield proc
    finally:
        terminar_arvore(proc)


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


async def main(a):
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    if a.rapido:
        cfg.update(records=[10, 100], concurrency=[1, 10], requests_per_run=50,
                   warmup_requests=10, repetitions=2)
    out = Path(a.out) if a.out else AQUI / ("results/rapido" if a.rapido else "results")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(cfg["seed"])

    load_dotenv(RAIZ / ".env")
    jwt_secret = os.environ.get("JWT_SECRET") or secrets.token_hex(32)
    chave = os.environ.get("BACKEND_KEY") or secrets.token_hex(32)
    env = {**os.environ,
           "JWT_SECRET": jwt_secret, "BACKEND_KEY": chave,
           "PSEUDONIM_KEY": os.environ.get("PSEUDONIM_KEY") or secrets.token_hex(32),
           "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": str(PORTA_BACKEND),
           "MIDDLEWARE_HOST": "127.0.0.1", "MIDDLEWARE_PORT": str(PORTA_MIDDLEWARE),
           "BACKEND_URL": f"http://127.0.0.1:{PORTA_BACKEND}",
           "RISCO_ATIVO": "0",                       # política normal, sem depender da hora
           "METRICAS_ENTROPIA": "1" if a.entropia else "0"}
    urls = {"direct": f"http://127.0.0.1:{PORTA_BACKEND}/clientes",
            "middleware": f"http://127.0.0.1:{PORTA_MIDDLEWARE}/clientes"}

    raw, runs, payload = [], [], []
    for n in cfg["records"]:
        env["BACKEND_N_REGISTOS"] = str(n)
        with servidor("backend.app", PORTA_BACKEND, env), \
             servidor("middleware.app", PORTA_MIDDLEWARE, env) as mw:
            headers = {p: {"direct": {"X-Backend-Key": chave},
                           "middleware": {"Authorization": f"Bearer {gerar_token(p, jwt_secret, 1440)}"}}
                       for p in cfg["profiles"]}

            # Tamanho e H(X): determinísticos, uma resposta por perfil e volume
            probe = Client(1)
            for prof in cfg["profiles"]:
                data = {}
                for path, url in urls.items():
                    status, body = await probe.get(url, headers[prof][path])
                    if status != 200:
                        raise SystemExit(f"{path} {prof} n={n}: HTTP {status}")
                    data[path] = json.loads(body)
                orig, trans = data["direct"], data["middleware"]
                so, st = tamanho_json_bytes(orig), tamanho_json_bytes(trans)
                payload.append({"profile": prof, "n": n, "S_orig": so, "S_trans": st,
                                "delta_D": so - st, "reduction_pct": 100 * (so - st) / so,
                                "H_orig": entropia_total(orig),
                                "H_trans": entropia_resposta(trans, isinstance(trans, dict))})
            await probe.close()
            write(out / "payload.csv", payload)

            for rep in range(1, cfg["repetitions"] + 1):
                conditions = [(p, c) for p in cfg["profiles"] for c in cfg["concurrency"]]
                rng.shuffle(conditions)
                for prof, conc in conditions:
                    paths = list(urls)
                    rng.shuffle(paths)
                    for path in paths:
                        url, hdr = urls[path], headers[prof][path]
                        client = Client(conc)
                        await load(client, url, hdr, cfg["warmup_requests"], conc)   # descartado
                        mon = Monitor(mw.pid) if path == "middleware" else None
                        if mon:
                            mon.start()
                        t0 = time.perf_counter()
                        res = await load(client, url, hdr, cfg["requests_per_run"], conc)
                        wall = time.perf_counter() - t0
                        cpu, mem, peak = mon.stop() if mon else ("", "", "")
                        await client.close()

                        key = {"rep": rep, "path": path, "profile": prof, "n": n, "concurrency": conc}
                        raw += [{**key, "latency_ms": ms, "ok": int(ok), "bytes": b} for ms, ok, b in res]
                        lat = [ms for ms, ok, _ in res if ok]
                        if not lat:
                            raise SystemExit(f"Todos os pedidos falharam: {key}")
                        runs.append({**key, "mean_ms": np.mean(lat), "p50_ms": np.percentile(lat, 50),
                                     "p95_ms": np.percentile(lat, 95), "rps": len(lat) / wall,
                                     "errors": len(res) - len(lat), "cpu_pct": cpu,
                                     "rss_mean_mb": mem, "rss_peak_mb": peak})
                write(out / "raw.csv", raw)
                write(out / "runs.csv", runs)
                print(f"n={n}: repetição {rep}/{cfg['repetitions']} concluída", flush=True)

    meta = {"config": cfg, "entropia_no_middleware": a.entropia, "client": "httpx" if httpx else "urllib+threads",
            "platform": __import__("platform").platform(), "python": __import__("platform").python_version(),
            "cpus": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
            "date": time.strftime("%Y-%m-%d %H:%M:%S")}
    (out / "environment.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(AQUI / "config.json"))
    ap.add_argument("--out")
    ap.add_argument("--rapido", action="store_true", help="ensaio curto")
    ap.add_argument("--entropia", action="store_true", help="liga H(X) no middleware")
    asyncio.run(main(ap.parse_args()))
