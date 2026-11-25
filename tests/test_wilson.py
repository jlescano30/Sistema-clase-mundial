"""Wilson (canal de WhatsApp / Teams de la Torre): intenciones, seguridad y webhooks, sin red."""
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from scm import wilson

D = {"hoy": "2026-11-20", "vivo": {"hora": "20/11 11:49"},
     "meta": {"total": 1000, "entregado": 140, "componentes": [
         {"id": "mexico", "nombre": "Proyecto México · 1.ª entrega", "meta": 600, "vamos": 60, "falta": 540, "pct": 0.1},
         {"id": "nov_exp", "nombre": "Noviembre · exportación", "meta": 400, "vamos": 80, "falta": 320, "pct": 0.2}]},
     "areas": [{"id": "engaste", "meta": 700, "dias": [{"fecha": "2026-11-19", "hicimos": 100}, {"fecha": "2026-11-20", "hicimos": 10}]}],
     "como_vamos": {"proyeccion": [{"id": "engaste", "ritmo": 100, "necesario": 200, "pct": 0.5}],
                    "veredicto": {"cumple": False, "mensaje": "Llegaríamos al 54 %.", "acciones": [{"quien": "RRHH", "que": "Sumar 63"}]}},
     "directorio": {"dias": [{"fecha": "2026-11-19", "en_curso": False,
                              "etapas": {"engaste": {"personas": 58, "plan": 167, "pct": 0.6}},
                              "engaste": {"P1_T1": {"cantidad": 60, "engastadores": 27, "maquinas": 29}, "T2": {"cantidad": 40}},
                              "maquinas": {"T1": {"usadas": 36, "operativas": 44, "paradas": 8}}}]}}
RESP = [{"proceso": "Engaste Dia", "responsable": "Luis Cubas / Martín"}, {"proceso": "Engaste Noche", "responsable": "John Trujillo"},
        {"proceso": "Enrollado", "responsable": "Adriel / Alexis"}]


def test_intenciones():
    it = wilson.intencion
    assert it("hola")[0] == "menu"
    assert it("¿Cuántos engastes vamos?") == ("area", "engaste")
    assert it("cuanto enrollado hicimos") == ("area", "acondicionado")
    assert it("¿Quién es el líder de engaste?")[0] == "lideres"
    assert it("¿Cuánto PT llevamos de México?") == ("componentes", "mexico")
    assert it("¿cuántas personas hay hoy?")[0] == "personas"
    assert it("¿Vamos a cumplir la meta?")[0] == "cumplir"
    assert it("¿qué opinas del clima?")[0] == "ia"


def test_respuestas_con_los_numeros_del_tablero(monkeypatch):
    monkeypatch.setattr(wilson, "responsables", lambda: RESP)
    t, it, modo = wilson.responder("¿Cuántos engastes vamos?", D)
    assert modo == "reglas" and "*110*" in t and "Planta 1 · turno 1: 60" in t and "58 personas" in t
    t, _, _ = wilson.responder("quien es el responsable de engaste noche", D)
    assert "John Trujillo" in t and "Luis" not in t
    t, _, _ = wilson.responder("líder de engaste", D)
    assert "Luis Cubas" in t and "John Trujillo" in t and "Adriel" not in t
    t, _, _ = wilson.responder("PT de México", D)
    assert "*60* de 600" in t
    t, _, _ = wilson.responder("máquinas paradas", D)
    assert "36 de 44" in t


def test_nombres_no_van_al_modelo(monkeypatch):
    from scm import agente
    visto = {}
    monkeypatch.setattr(wilson, "responsables", lambda: RESP)
    monkeypatch.setattr(agente, "responder", lambda p, h, g: visto.setdefault("p", p) and {"respuesta": "ok", "modo": "ia"})
    wilson.responder("¿Por qué John Trujillo rinde menos que Luis Cubas?", D)
    assert "John" not in visto["p"] and "Luis Cubas" not in visto["p"] and "[persona]" in visto["p"]


def test_lista_blanca_y_limite(monkeypatch):
    monkeypatch.setenv("SCM_WILSON_WHATSAPP", "51999888777, 51911222333")
    assert wilson.autorizado("whatsapp", "51999888777") and not wilson.autorizado("whatsapp", "51900000000")
    assert not wilson.autorizado("teams", "cualquiera")
    assert wilson.atender("whatsapp", "51900000000", "hola", lambda: D) is None   # silencio a desconocidos
    monkeypatch.setattr(wilson, "LIMITE", (2, 600))
    u = "prueba-limite"
    assert wilson.dentro_del_limite(u, 0) and wilson.dentro_del_limite(u, 1) and not wilson.dentro_del_limite(u, 2)
    assert wilson.dentro_del_limite(u, 700)


def test_firma_whatsapp():
    cuerpo = b'{"entry": []}'
    firma = "sha256=" + hmac.new(b"secreto", cuerpo, hashlib.sha256).hexdigest()
    assert wilson.firma_whatsapp_valida(cuerpo, firma, "secreto")
    assert not wilson.firma_whatsapp_valida(cuerpo, firma, "otro") and not wilson.firma_whatsapp_valida(cuerpo, None, "secreto")


def test_webhooks(monkeypatch):
    from scm import api
    c = TestClient(api.app)
    monkeypatch.setenv("SCM_WA_VERIFY_TOKEN", "abc")
    assert c.get("/api/wilson/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "abc", "hub.challenge": "42"}).text == "42"
    assert c.get("/api/wilson/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "x"}).status_code == 403
    monkeypatch.setenv("SCM_WA_APP_SECRET", "secreto")
    assert c.post("/api/wilson/whatsapp", content=b"{}", headers={"X-Hub-Signature-256": "sha256=00"}).status_code == 401
    cuerpo = json.dumps({"entry": []}).encode()
    firma = "sha256=" + hmac.new(b"secreto", cuerpo, hashlib.sha256).hexdigest()
    assert c.post("/api/wilson/whatsapp", content=cuerpo, headers={"X-Hub-Signature-256": firma,
                                                                    "Content-Type": "application/json"}).status_code == 200
    monkeypatch.setenv("SCM_TEAMS_APP_ID", "app")
    assert c.post("/api/wilson/teams", json={"type": "message"}).status_code == 401   # sin JWT del Bot Framework
    monkeypatch.setenv("SCM_API_KEY", "k")
    assert c.post("/api/wilson", json={"pregunta": "hola"},
                  headers={"X-MS-CLIENT-PRINCIPAL-NAME": "falso@x.com"}).status_code == 401   # no acepta la cabecera del proxy
    r = c.post("/api/wilson", json={"pregunta": "hola"}, headers={"X-Api-Key": "k"})
    assert r.status_code == 200 and "Wilson" in r.json()["respuesta"]


def test_formato_teams():
    assert wilson.para_teams("*Engaste*\nlinea") == "**Engaste**\n\nlinea"


def test_flujo_por_proyecto():
    d = dict(D)
    d["directorio"] = dict(D["directorio"], flujo={"desde": "2026-11-01", "etapas": [
        {"id": "ENGASTE", "nombre": "Engaste", "fuente": "Satélite", "proyectos": {
            "TOT": {"real_acum": 1000, "meta": 4000, "meta_acum": 2000, "vs_meta_fecha": 0.5, "real_ayer": 90, "personas_ayer": 50},
            "MEX": {"real_acum": 600, "meta": 2000, "avance": 0.3, "real_ayer": 60, "personas_ayer": 30},
            "EXP": {"real_acum": 300}, "NAC": {"real_acum": 100}}},
        {"id": "ENSACHETADO", "nombre": "· de ello ensachetado", "fuente": "mesas 101-103", "proyectos": {"TOT": {"real_acum": 77}}}]})
    it = wilson.intencion
    assert it("cuanto engaste de mexico") == ("area_proyecto", "engaste|MEX")
    assert it("¿Cuánto ensachetado hicimos?") == ("area_proyecto", "ensachetado|TOT")
    assert it("resumen del flujo")[0] == "flujo" and it("dame sugerencias")[0] == "sugerencias"
    assert it("¿Cuánto PT llevamos de México?") == ("componentes", "mexico")
    t, _, _ = wilson.responder("cuanto engaste de mexico", d)
    assert "*600* de 2,000" in t and "30" in t and "Exportación 300" in t
    t, _, _ = wilson.responder("resumen del flujo", d)
    assert "*1,000*" in t and "600 / 300 / 100" in t


def test_canal_interno_teams_socket(monkeypatch):
    """Conector Socket Mode → /api/wilson/canal: exige la clave, aplica la lista blanca de Teams y el comodín *."""
    from scm import api, api_wilson
    c = TestClient(api.app)
    monkeypatch.setenv("SCM_API_KEY", "k")
    monkeypatch.setattr(api_wilson, "_tablero", lambda: D)
    cuerpo = {"canal": "teams", "usuario": "00000000-aaaa", "pregunta": "hola"}
    assert c.post("/api/wilson/canal", json=cuerpo).status_code == 401                                  # sin clave
    assert c.post("/api/wilson/canal", json={**cuerpo, "canal": "web"}, headers={"X-Api-Key": "k"}).status_code == 422
    monkeypatch.setenv("SCM_WILSON_TEAMS", "11111111-bbbb")
    assert c.post("/api/wilson/canal", json=cuerpo, headers={"X-Api-Key": "k"}).json()["respuesta"] is None   # no autorizado
    monkeypatch.setenv("SCM_WILSON_TEAMS", "00000000-aaaa")
    r = c.post("/api/wilson/canal", json=cuerpo, headers={"X-Api-Key": "k"}).json()["respuesta"]
    assert "Wilson" in r and "\n\n" in r                                                                # formato Teams
    monkeypatch.setenv("SCM_WILSON_TEAMS", "*")
    assert wilson.autorizado("teams", "cualquier-id") and not wilson.autorizado("teams", "")
    assert not wilson.autorizado("whatsapp", "51900000000")


def test_conector_socket_sin_sdk(monkeypatch):
    """El conector se importa sin el SDK de Teams (solo lo usa main) y filtra el tenant."""
    from scm import wilson_teams_socket as ws
    monkeypatch.setenv("TENANT_ID", "unilene")
    assert ws.tenant_valido("unilene") and not ws.tenant_valido("otro") and ws.tenant_valido(None)
    monkeypatch.delenv("CLIENT_ID", raising=False)
    assert ws.probar() == 2                                                                             # faltan variables
