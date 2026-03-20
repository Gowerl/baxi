import pandas as pd
import json
import requests
from datetime import datetime, timedelta
from config import client, OTP_URL

# --- DATEN LADEN ---
# Die stops.txt wird genutzt, um Ortsnamen in Geokoordinaten zu übersetzen[cite: 1, 41].
stops_df = pd.read_csv("stops.txt")

# Original GraphQL Query
QUERY = """
query trip($from: Location!, $to: Location!, $dateTime: DateTime) {
  trip(from: $from, to: $to, dateTime: $dateTime) {
    tripPatterns {
      aimedStartTime
      aimedEndTime
      legs {
        mode
        fromPlace { name }
        toPlace { name }
        line { publicCode name }
      }
    }
  }
}
"""

# --- LLM INPUT PARSING ---
def parse_user_input(user_input):
    prompt = f"Extrahiere JSON: from, to, date, time. Keine Defaults. Anfrage: '{user_input}'"
    res = client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"}
    )
    return json.loads(res.choices[0].message.content)

# --- DATUM NORMALISIEREN ---
def normalize_datetime(date_input, time_input):
    now = datetime.now()
    if not date_input or date_input.lower() == "heute":
        date = now.strftime("%Y-%m-%d")
    elif date_input.lower() == "morgen":
        date = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        try:
            date = datetime.strptime(date_input, "%d.%m.%Y").strftime("%Y-%m-%d")
        except:
            date = date_input

    time_input = str(time_input).lower().replace("uhr", "").strip()
    time = time_input if ":" in time_input else f"{time_input.zfill(2)}:00"
    return date, time

# --- PRÄZISE HALTESTELLEN-AUSWAHL ---
def select_specific_stop(city_name, role="Abfahrt"):
    city_name_lower = city_name.lower()
    
    # Präziser Filter: Ortsteil-Check (Name gefolgt von Komma oder Leerzeichen)
    # Verhindert, dass "Bärnauer Straße" bei der Suche nach "Bärnau" erscheint.
    matches = stops_df[
        (stops_df['stop_name'].str.lower().str.startswith(city_name_lower + ",")) | 
        (stops_df['stop_name'].str.lower().str.startswith(city_name_lower + " ")) |
        (stops_df['stop_name'].str.lower() == city_name_lower)
    ].copy()

    # Filtert technische Abzweigungen aus [cite: 12, 13, 20]
    matches = matches[~matches['stop_name'].str.contains("Abzw|Sägmühle", case=False, na=False)]

    if matches.empty:
        # Fallback: Falls gar nichts gefunden wurde, probiere die Enthält-Suche
        matches = stops_df[stops_df['stop_name'].str.lower().str.contains(city_name_lower)].copy()
        matches = matches[~matches['stop_name'].str.contains("Abzw|Sägmühle", case=False, na=False)]

    if matches.empty:
        return []

    if len(matches) == 1:
        return [matches.iloc[0].to_dict()]

    print(f"\n📍 In {city_name.capitalize()} gibt es mehrere Haltestellen.")
    print(f"An welcher Haltestelle möchten Sie {'einsteigen' if role == 'Abfahrt' else 'aussteigen'}?")
    
    # Erweitertes Limit auf 15, damit auch Schmuckerhof (ID 666) erscheint [cite: 28]
    stop_list = matches.head(15).to_dict('records') 
    for i, stop in enumerate(stop_list):
        print(f"{i+1} = {stop['stop_name']}")
    
    choice = input(f"Ihre Auswahl (1-{len(stop_list)}) oder Enter für alle: ")
    if choice.isdigit() and 1 <= int(choice) <= len(stop_list):
        return [stop_list[int(choice)-1]]
    
    return stop_list

# --- ROUTEN LOGIK ---
def get_routes_smart(start_stop_list, end_stop_list, date, time):
    target_dt = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
    check_offsets = [-30, 0, 90]
    all_results = []
    
    for offset in check_offsets:
        current_dt = target_dt + timedelta(minutes=offset)
        current_t = current_dt.strftime("%H:%M")
        
        for start in start_stop_list:
            for end in end_stop_list:
                vars = {
                    "from": {"coordinates": {"latitude": start['stop_lat'], "longitude": start['stop_lon']}},
                    "to": {"coordinates": {"latitude": end['stop_lat'], "longitude": end['stop_lon']}},
                    "dateTime": f"{date}T{current_t}:00"
                }
                try:
                    resp = requests.post(OTP_URL, json={"query": QUERY, "variables": vars}).json()
                    patterns = resp.get("data", {}).get("trip", {}).get("tripPatterns", [])
                    for p in patterns:
                        if any(leg["mode"] != "foot" for leg in p["legs"]):
                            all_results.append({
                                "start_time": p["aimedStartTime"],
                                "end_time": p["aimedEndTime"],
                                "start_stop": start["stop_name"],
                                "end_stop": end["stop_name"],
                                "legs": p["legs"]
                            })
                except:
                    continue
    return all_results, target_dt

# --- AUSGABE ---
def print_best(routes, target_dt):
    if not routes:
        print("\n❌ Leider keine Verbindung gefunden.")
        return
    
    unique = {r["start_time"]: r for r in routes}.values()
    sorted_res = sorted(unique, key=lambda x: abs((datetime.fromisoformat(x["start_time"].replace("Z", "+00:00")).replace(tzinfo=None) - target_dt).total_seconds()))
    
    print(f"\n✅ Top Verbindungen rund um {target_dt.strftime('%H:%M')} Uhr:")
    print("⚠️  WICHTIG: Jede BAXI-Fahrt muss vorab angemeldet werden!")
    print("📞 BAXI-Zentrale: 09631 / 7031 - 0 (mind. 60 Min. vor Abfahrt)")
    
    for r in sorted_res[:3]:
        s_dt = r['start_time'][11:16]
        e_dt = r['end_time'][11:16]
        print(f"\n🕒 {s_dt} -> {e_dt} | Abfahrt: {r['start_stop']}")
        
        for leg in r["legs"]:
            line_code = leg['line']['publicCode'] if leg['line'] else None
            if line_code:
                print(f"    📞 BAXI {line_code}: {leg['fromPlace']['name']} -> {leg['toPlace']['name']} (Anmeldung erforderlich)")
            else:
                print(f"    🚶 Fußweg: {leg['fromPlace']['name']} -> {leg['toPlace']['name']}")
        print("-" * 55)

# --- MAIN ---
def main():
    while True:
        print("\n--- BAXI Smart Routing ---")
        print("1 = Freitext-Suche")
        print("2 = Geführte Eingabe")
        print("3 = Test-Beispiele (Bärnau -> Tirschenreuth)")
        print("q = Programm beenden")
        mode = input("Ihre Wahl: ")

        if mode.lower() == 'q': break
        
        from_c, to_c, d, t = None, None, None, None

        if mode == "3":
            print("\nTest-Szenarien (25.03.2026):")
            print("a) Fahrt gegen 08:00 Uhr | b) Fahrt gegen 12:00 Uhr")
            test_mode = input("Wahl (a/b): ").lower()
            from_c, to_c, d = "Bärnau", "Tirschenreuth", "25.03.2026"
            t = "08:00" if test_mode == "a" else "12:00"
        elif mode == "1":
            user_input = input("\nWie kann ich Ihnen helfen? (z.B. 'Ich muss morgen um 8 von Bärnau nach TIR'): ")
            info = parse_user_input(user_input)
            from_c, to_c, d, t = info.get("from"), info.get("to"), info.get("date"), info.get("time")

        if not from_c: from_c = input("📍 Wo wollen Sie abfahren? ")
        if not to_c: to_c = input("🎯 Was ist Ihr Zielort? ")
        if not t: t = input("⏰ Um welche Zeit würden Sie gerne losfahren? ")
        if not d: d = input("📅 An welchem Datum? (z.B. DD.MM.YYYY oder 'heute') ")

        # Präzise Auswahl der Haltestellen
        start_stop_list = select_specific_stop(from_c, "Abfahrt")
        end_stop_list = select_specific_stop(to_c, "Ziel")

        if not start_stop_list or not end_stop_list:
            print("❌ Einer der Orte konnte leider nicht gefunden werden.")
            continue

        d_norm, t_norm = normalize_datetime(d, t)
        print(f"\n🔎 Suche nach den besten Verbindungen...")

        routes, target_dt = get_routes_smart(start_stop_list, end_stop_list, d_norm, t_norm)
        print_best(routes, target_dt)

if __name__ == "__main__":
    main()