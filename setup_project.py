import os
import shutil

# Definition der neuen Struktur
folders = ['backend', 'frontend', 'otp']
files_to_move = {
    'main.py': 'backend/main.py',
    'stops.txt': 'backend/stops.txt',
    'requirements.txt': 'backend/requirements.txt',
    'config.py': 'backend/config.py'
}

def setup():
    print("🚀 Starte Projekt-Strukturierung...")

    # 1. Ordner erstellen
    for folder in folders:
        if not os.path.exists(folder):
            os.makedirs(folder)
            print(f"✅ Ordner erstellt: {folder}")

    # 2. Dateien verschieben
    for src, dest in files_to_move.items():
        if os.path.exists(src):
            shutil.move(src, dest)
            print(f"📦 Verschoben: {src} -> {dest}")
        else:
            print(f"⚠️  Datei nicht gefunden: {src}")

    # 3. .gitignore erstellen
    gitignore_content = """# Python
__pycache__/
*.py[cod]
venv/
.env

# SENSITIVE DATEN
backend/config.py

# Firebase & Next.js
node_modules/
.next/
out/
.firebase/
"""
    with open(".gitignore", "w") as f:
        f.write(gitignore_content)
    print("🔒 .gitignore Sicherheitsdatei erstellt.")

    print("\n✨ Fertig! Deine Struktur ist jetzt bereit für GitHub.")

if __name__ == "__main__":
    setup()