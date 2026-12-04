"""Tests du module météo avec des données simulées (sans Internet).
Lancer :  python tests/test_meteo.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "interface"))
import meteo

MAINTENANT = 1_800_000_000

def fabriquer(t_jour, t_nuit, hr_jour, hr_nuit, pluie_par_jour=0.0, jours=8):
    """8 jours de données horaires (le dernier jour est partiel : cas réel)."""
    temps, T, HR, P = [], [], [], []
    for k in range(jours * 24):
        t = MAINTENANT - (jours * 24 - 1 - k) * 3600
        h = (t // 3600) % 24
        jour = 8 <= h < 20
        temps.append(t); T.append(t_jour if jour else t_nuit)
        HR.append(hr_jour if jour else hr_nuit)
        P.append(pluie_par_jour / 24)
    return {"utc_offset_seconds": 0,
            "hourly": {"time": temps, "temperature_2m": T, "relative_humidity_2m": HR, "precipitation": P}}

def verifier(nom, cond, attendu):
    ok = cond == attendu
    print(("[OK] " if ok else "[ECHEC] ") + nom, "" if ok else f"(obtenu {cond}, attendu {attendu})")
    return ok

def main():
    res = []
    # 1. Période fraîche, très humide, pluvieuse -> conditions du mildiou
    r = meteo.resumer(fabriquer(20, 12, 95, 97, pluie_par_jour=3), MAINTENANT)
    c = meteo.conditions_deduites(r)
    res += [verifier("frais/humide : humidité > 90", c["humidite_elevee_sup_90"][0], True),
            verifier("frais/humide : T modérée 15-26", c["temperature_moderee_15_26"][0], True),
            verifier("frais/humide : pluie récente", c["pluie_recente"][0], True),
            verifier("frais/humide : pas chaud et sec", c["temps_chaud_et_sec"][0], False)]
    # 2. Chaud et sec -> acariens
    r = meteo.resumer(fabriquer(38, 24, 25, 40), MAINTENANT)
    c = meteo.conditions_deduites(r)
    res += [verifier("chaud/sec : temps chaud et sec", c["temps_chaud_et_sec"][0], True),
            verifier("chaud/sec : pas d'humidité élevée", c["humidite_elevee"][0], False),
            verifier("chaud/sec : températures élevées", c["temperatures_elevees"][0], True),
            verifier("chaud/sec : pas de pluie récente", c["pluie_recente"][0], False)]
    # 3. Résumé
    res += [verifier("résumé : 168 heures", r["heures"], 168)]
    # 4. Données insuffisantes
    try:
        meteo.resumer(fabriquer(20, 12, 80, 90, jours=1), MAINTENANT)
        res.append(verifier("moins de 48 h -> erreur", False, True))
    except meteo.ErreurMeteo:
        res.append(verifier("moins de 48 h -> erreur", True, True))
    # 5. Téléchargement simulé : l'URL contient les bons paramètres
    vue = {}
    def faux_http(url):
        vue["url"] = url
        return fabriquer(25, 15, 60, 80)
    meteo.telecharger("Agadir", http_get=faux_http)
    u = vue["url"]
    res += [verifier("URL : past_days=7", "past_days=7" in u, True),
            verifier("URL : unixtime", "timeformat=unixtime" in u, True),
            verifier("URL : variables horaires", "relative_humidity_2m" in u and "precipitation" in u, True)]
    # 6. Panne réseau -> ErreurMeteo (pas de plantage)
    def http_en_panne(url): raise meteo.ErreurMeteo("réseau coupé")
    try:
        meteo.telecharger("Agadir", http_get=http_en_panne); res.append(verifier("panne réseau", False, True))
    except meteo.ErreurMeteo:
        res.append(verifier("panne réseau gérée", True, True))
    # 7. Toutes les conditions déduites existent dans la base Prolog
    base = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prolog", "faits.pl"), encoding="utf-8").read()
    manquantes = [k for k in meteo.conditions_deduites(r) if f", {k}," not in base and f", {k})" not in base]
    res.append(verifier("conditions météo connues de faits.pl", manquantes, []))
    print(f"\n{sum(res)} / {len(res)} tests réussis")
    sys.exit(0 if all(res) else 1)

main()
