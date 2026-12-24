"""A pretend Netatmo cloud with a small house, to try the lights without real ones."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class Casa:
    def __init__(self, port: int = 0):
        self.salas = [("r1", "Salón"), ("r2", "Cocina"), ("r3", "Habitación"), ("r4", "Pasillo")]
        self.mods = {  # id: type, name, room, state
            "g": ("NLG", "Gateway", None, {}),
            "l1": ("NLFN", "Lámpara mesa", "r1", {"on": False, "brightness": 40}),
            "l2": ("NLL", "Techo", "r1", {"on": True}),
            "l3": ("NLL", "Techo", "r2", {"on": False}),
            "l4": ("NLF", "Mesita", "r3", {"on": False, "brightness": 70}),
            "l5": ("NLPT", "Pasillo", "r4", {"on": False}),
            "p1": ("NLP", "Nevera", "r2", {"on": True}),
            "p2": ("NLC", "Radiador", "r3", {"on": True}),
        }
        self.token, self.refresh, self.n, self.caidas, self.pedidos = "", "r0", 0, set(), []
        casa = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _di(self, d, cod=200):
                self.send_response(cod)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(d).encode())

            def _entra(self):
                if self.headers.get("Authorization") == f"Bearer {casa.token}" and casa.token:
                    return True
                self._di({"error": {"code": 3, "message": "Access token expired"}}, 403)
                return False

            def do_GET(self):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == "/oauth2/authorize":
                    casa.pedidos.append(q)
                    self.send_response(302)
                    self.send_header("Location", f"{q['redirect_uri']}?state={q['state']}&code=c1")
                    self.end_headers()
                    return
                if not self._entra():
                    return
                if u.path == "/api/homesdata":
                    self._di({"body": {"homes": [
                        {"id": "vacia", "name": "Otra"},
                        {"id": "h", "name": "Casa", "coordinates": [2.17, 41.38], "rooms": [{"id": i, "name": n} for i, n in casa.salas],
                         "modules": [{"id": i, "type": t, "name": n, **({"room_id": r, "bridge": "g"} if r else {})} for i, (t, n, r, _) in casa.mods.items()]}]}})
                elif u.path == "/api/homestatus" and q.get("home_id") == "h":
                    self._di({"body": {"home": {"id": "h", "modules": [{"id": i, "type": m[0], "reachable": i not in casa.caidas, **m[3]} for i, m in casa.mods.items()]}}})
                else:
                    self._di({"error": {"code": 21, "message": "Invalid"}}, 400)

            def do_POST(self):
                t = self.rfile.read(int(self.headers["Content-Length"])).decode()
                if self.path == "/oauth2/token":
                    q = {k: v[0] for k, v in parse_qs(t).items()}
                    bien = q["client_id"] == "cliente12345" and q["client_secret"] == "secreto12345"
                    if not bien or (q["grant_type"] == "refresh_token" and q["refresh_token"] != casa.refresh):
                        return self._di({"error": "invalid_grant"}, 400)
                    casa.n += 1
                    casa.token, casa.refresh = f"t{casa.n}", f"r{casa.n}"  # the old ones die
                    return self._di({"access_token": casa.token, "refresh_token": casa.refresh, "expires_in": 10800})
                if not self._entra():
                    return
                h = json.loads(t)["home"]
                malas = []
                for m in h["modules"]:
                    assert h["id"] == "h" and m["bridge"] == "g" and m["id"][0] == "l", m
                    if m["id"] in casa.caidas:
                        malas.append({"code": 6, "id": m["id"]})
                        continue
                    e = casa.mods[m["id"]][3]
                    if "brightness" in m:
                        e.update(on=True, brightness=m["brightness"])
                    else:
                        e["on"] = m["on"]
                self._di({"status": "ok", "time_server": 1, **({"body": {"errors": malas}} if malas else {})})

        self.srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def on(self):
        return sorted(i for i, m in self.mods.items() if i[0] == "l" and m[3]["on"])
