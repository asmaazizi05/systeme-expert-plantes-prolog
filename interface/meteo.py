"""
Météo automatique (Open-Meteo) : répond toute seule à certaines questions du système.

- Données : API gratuite Open-Meteo (https://open-meteo.com, licence CC BY 4.0,
  usage non commercial) - à citer : « Weather data by Open-Meteo.com ».
- Aucune bibliothèque externe (urllib de Python).
- Les seuils ci-dessous sont définis ICI et nulle part ailleurs : ce sont des
  estimations à justifier dans le rapport. Ceux marqués [SOURCE] viennent de la
  littérature utilisée pour la base (voir feuille Sources de l'Excel).
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

JOURS = 7
API = "https://api.open-meteo.com/v1/forecast"

VILLES = {
    "Agadir": (30.4278, -9.5981),
    "Taroudant": (30.4703, -8.8769),
    "Marrakech": (31.6295, -7.9811),
    "Casablanca": (33.5731, -7.5898),
    "El Jadida": (33.2316, -8.5007),
    "Rabat": (34.0209, -6.8416),
    "Kénitra": (34.2610, -6.5802),
    "Fès": (34.0331, -5.0003),
    "Meknès": (33.8935, -5.5473),
    "Beni Mellal": (32.3373, -6.3498),
    "Tanger": (35.7595, -5.8340),
    "Berkane": (34.9200, -2.3200),
    "Oujda": (34.6867, -1.9114),
    "Dakhla": (23.6848, -15.9580),
}

# --- seuils (voir docstring) ---
HR_ELEVEE = 75            # % humidité moyenne : humidité élevée (estimation)
HR_SUP_90 = 90            # % [SOURCE] mildiou : humidité > 90 %
HEURES_HR90_MIN = 24      # h sur 7 j avec HR >= 90 % (estimation)
HR_MOUILLAGE = 95         # % : proxy du feuillage mouillé (estimation)
HEURES_MOUILLAGE = 4      # h consécutives [SOURCE] botrytis : eau libre 4 à 6 h
PLUIE_RECENTE_MM = 5.0    # mm cumulés sur 7 j (estimation)
PLUIE_48H_MM = 1.0        # mm sur 48 h : feuillage mouillé (estimation)
T_MODEREE_MILDIOU = (15, 26)   # °C [SOURCE] UC IPM
T_SEPTORIOSE = (16, 27)        # °C [SOURCE] Missouri Botanical Garden
T_TACHE_BACT = (24, 30)        # °C [SOURCE] Univ. Minnesota
T_ALTERNARIOSE_MAX = (28, 32)  # °C [SOURCE] UF/IFAS (infection rapide à 28-30 °C)
T_FRAICHE = 18                 # °C moyenne < 18 (estimation)
T_CHAUD_SEC = (30, 55, 2.0)    # tmax moy >= 30 °C, HR <= 55 %, pluie < 2 mm (estimation)
T_ELEVEE = 32                  # °C tmax moyenne (estimation)
T_OIDIUM_MAX = 30              # °C [SOURCE] UC IPM : températures douces (< 30 °C)


class ErreurMeteo(RuntimeError):
    pass


def _http_get(url):
    try:
        with urllib.request.urlopen(url, timeout=12) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
        raise ErreurMeteo(f"Météo indisponible ({e}).") from e


def telecharger(ville, http_get=_http_get):
    """Retourne la réponse brute d'Open-Meteo pour les 7 derniers jours."""
    if ville not in VILLES:
        raise ErreurMeteo(f"Ville inconnue : {ville}")
    lat, lon = VILLES[ville]
    params = {
        "latitude": lat, "longitude": lon,
        "hourly": "temperature_2m,relative_humidity_2m,precipitation",
        "past_days": JOURS, "forecast_days": 1,
        "timeformat": "unixtime", "timezone": "auto",
    }
    return http_get(API + "?" + urllib.parse.urlencode(params))


def resumer(donnees, maintenant=None):
    """Calcule les indicateurs des 7 derniers jours (jusqu'à l'heure actuelle)."""
    maintenant = time.time() if maintenant is None else maintenant
    try:
        h = donnees["hourly"]
        temps, T, HR, P = h["time"], h["temperature_2m"], h["relative_humidity_2m"], h["precipitation"]
    except (KeyError, TypeError) as e:
        raise ErreurMeteo("Réponse Open-Meteo inattendue.") from e
    decalage = donnees.get("utc_offset_seconds", 0)

    lignes = [(t, a, b, c) for t, a, b, c in zip(temps, T, HR, P)
              if t is not None and maintenant - JOURS * 86400 < t <= maintenant
              and a is not None and b is not None]
    if len(lignes) < 48:
        raise ErreurMeteo("Pas assez de données météo (moins de 48 h).")

    t_moy = sum(l[1] for l in lignes) / len(lignes)
    hr_moy = sum(l[2] for l in lignes) / len(lignes)
    pluie = sum((l[3] or 0) for l in lignes)

    par_jour = {}
    for t, a, _, c in lignes:
        par_jour.setdefault((t + decalage) // 86400, []).append((a, c or 0))
    t_max_moy = sum(max(a for a, _ in v) for v in par_jour.values()) / len(par_jour)
    jours_pluie = sum(1 for v in par_jour.values() if sum(c for _, c in v) >= 1.0)

    plus_longue, serie = 0, 0
    for _, _, b, _ in lignes:
        serie = serie + 1 if b >= HR_MOUILLAGE else 0
        plus_longue = max(plus_longue, serie)

    pluie_48h = sum((l[3] or 0) for l in lignes if l[0] > maintenant - 48 * 3600)

    return {
        "heures": len(lignes),
        "t_moy": round(t_moy, 1),
        "t_max_moy": round(t_max_moy, 1),
        "hr_moy": round(hr_moy),
        "pluie_mm": round(pluie, 1),
        "jours_pluie": jours_pluie,
        "heures_hr90": sum(1 for l in lignes if l[2] >= HR_SUP_90),
        "serie_hr95_h": plus_longue,
        "pluie_48h_mm": round(pluie_48h, 1),
    }


def lignes_resume(r):
    """Texte court pour l'interface et le PDF."""
    return [
        f"Température moyenne : {r['t_moy']} °C (maximum moyen : {r['t_max_moy']} °C)",
        f"Humidité relative moyenne : {r['hr_moy']} %",
        f"Pluie cumulée : {r['pluie_mm']} mm ({r['jours_pluie']} jour(s) de pluie)",
        f"Heures avec humidité ≥ {HR_SUP_90} % : {r['heures_hr90']} h",
    ]


def _entre(x, borne):
    return borne[0] <= x <= borne[1]


def conditions_deduites(r):
    """
    Pour chaque condition de la base qu'on peut déduire de la météo :
    {identifiant: (vrai/faux, explication)}.
    """
    t, tmax, hr = r["t_moy"], r["t_max_moy"], r["hr_moy"]
    mouille = r["serie_hr95_h"] >= HEURES_MOUILLAGE or r["pluie_48h_mm"] >= PLUIE_48H_MM
    pluie_ok = r["pluie_mm"] >= PLUIE_RECENTE_MM
    chaud_sec = (tmax >= T_CHAUD_SEC[0] and hr <= T_CHAUD_SEC[1] and r["pluie_mm"] < T_CHAUD_SEC[2])
    hr_elev = hr >= HR_ELEVEE

    return {
        "humidite_elevee": (hr_elev, f"humidité moyenne {hr} % (seuil {HR_ELEVEE} %)"),
        "humidite_elevee_prolongee": (hr_elev and r["heures_hr90"] >= HEURES_HR90_MIN,
                                      f"{r['heures_hr90']} h à ≥ {HR_SUP_90} % (seuil {HEURES_HR90_MIN} h)"),
        "humidite_elevee_sup_90": (r["heures_hr90"] >= HEURES_HR90_MIN,
                                   f"{r['heures_hr90']} h à ≥ {HR_SUP_90} % (seuil {HEURES_HR90_MIN} h)"),
        "eau_libre_sur_plante_4_6h": (r["serie_hr95_h"] >= HEURES_MOUILLAGE,
                                      f"plus longue période à ≥ {HR_MOUILLAGE} % : {r['serie_hr95_h']} h"),
        "feuillage_mouille": (mouille, f"pluie 48 h : {r['pluie_48h_mm']} mm ; humidité ≥ {HR_MOUILLAGE} % pendant {r['serie_hr95_h']} h"),
        "pluie_recente": (pluie_ok, f"{r['pluie_mm']} mm en 7 jours (seuil {PLUIE_RECENTE_MM} mm)"),
        "climat_frais_humide_apres_pluie": (pluie_ok and t < 20, f"pluie {r['pluie_mm']} mm et température moyenne {t} °C (seuil 20 °C)"),
        "temperature_fraiche": (t < T_FRAICHE, f"température moyenne {t} °C (seuil {T_FRAICHE} °C)"),
        "temperature_moderee_15_26": (_entre(t, T_MODEREE_MILDIOU), f"température moyenne {t} °C (plage {T_MODEREE_MILDIOU[0]}-{T_MODEREE_MILDIOU[1]} °C)"),
        "temperature_16_27": (_entre(t, T_SEPTORIOSE), f"température moyenne {t} °C (plage {T_SEPTORIOSE[0]}-{T_SEPTORIOSE[1]} °C)"),
        "temperature_moderee": (t >= 15 and tmax < T_OIDIUM_MAX, f"moyenne {t} °C, maximum moyen {tmax} °C (< {T_OIDIUM_MAX} °C)"),
        "temperature_chaude_28_30": (_entre(tmax, T_ALTERNARIOSE_MAX), f"maximum moyen {tmax} °C (plage {T_ALTERNARIOSE_MAX[0]}-{T_ALTERNARIOSE_MAX[1]} °C)"),
        "temps_chaud_humide": (_entre(t, T_TACHE_BACT) and hr >= 70, f"température {t} °C (plage {T_TACHE_BACT[0]}-{T_TACHE_BACT[1]} °C) et humidité {hr} %"),
        "temps_chaud_et_sec": (chaud_sec, f"maximum moyen {tmax} °C, humidité {hr} %, pluie {r['pluie_mm']} mm"),
        "temperatures_elevees": (tmax >= T_ELEVEE, f"maximum moyen {tmax} °C (seuil {T_ELEVEE} °C)"),
    }
