# 🚀 Deployment – strona PFM (molkky.pl) na Linode + HTTPS

Instrukcja wdrożenia strony Polskiej Federacji Mölkky na **osobny, dedykowany serwer Linode**
(Ubuntu 24.04 LTS) z domeną i certyfikatem HTTPS.

> Zamień w poleceniach:
> - `172.105.10.20` → IP nowego serwera,
> - `nowa.molkky.pl` → domena, pod którą ma działać strona,
> - `SILNE_HASLO` → hasło do bazy.

---

## Spis kroków

1. Tworzenie serwera na Linode
2. Pierwsze logowanie i zabezpieczenie serwera
3. Użytkownik aplikacji `pfm`
4. Baza PostgreSQL
5. Kod z GitHuba
6. Środowisko Pythona i plik `.env`
7. Migracje, CSS, pliki statyczne, konto administratora
8. Gunicorn jako usługa systemd
9. Nginx
10. DNS
11. HTTPS (Certbot)
12. Pierwsze kroki w panelu
13. Aktualizacja aplikacji
14. Kopie zapasowe

---

## Ważne: domena

Pod `molkky.pl` działa dziś stara strona na WordPressie. Najbezpieczniej jest wdrożyć nową stronę
najpierw pod **subdomeną** (np. `nowa.molkky.pl`), sprawdzić ją z zarządem i dopiero potem
przełączyć `molkky.pl` (sekcja [Przełączenie na molkky.pl](#przełączenie-na-molkkypl)).

---

## 1. Tworzenie serwera na Linode

1. [cloud.linode.com](https://cloud.linode.com) → **Create → Linode**
2. Wybierz:
   - **Image**: **Ubuntu 24.04 LTS** (ma wymaganego przez Django 6 Pythona 3.12; na 22.04 go nie ma)
   - **Region**: Frankfurt (DE) – najbliżej Polski
   - **Plan**: **Shared CPU → Linode 2 GB** (zalecany: CMS przetwarza wgrywane zdjęcia).
     Nanode 1 GB też da radę, ale dodaj swap (krok 2).
   - **Linode Label**: np. `pfm-web`
3. **Root Password**: silne hasło. **SSH Keys**: dodaj swój klucz publiczny
   (`cat ~/.ssh/id_ed25519.pub` na swoim komputerze; nie masz klucza → `ssh-keygen -t ed25519`).
4. **Add-ons → Backups**: zaznacz (kilka $/mies., codzienne automatyczne kopie całego serwera).
5. **Create Linode** i zanotuj **IPv4** (np. `172.105.10.20`).

---

## 2. Pierwsze logowanie i zabezpieczenie serwera

```bash
ssh root@172.105.10.20
```

### 2a. Aktualizacja, strefa czasowa, nazwa

```bash
apt update && apt upgrade -y
timedatectl set-timezone Europe/Warsaw
hostnamectl set-hostname pfm-web
```

### 2b. Logowanie tylko kluczem SSH

Root może logować się wyłącznie kluczem, a logowanie hasłem jest wyłączone dla wszystkich.
Najpierw sprawdź, że logujesz się kluczem (`ssh root@172.105.10.20` nie pyta o hasło), dopiero
potem:

```bash
printf "PermitRootLogin prohibit-password\nPasswordAuthentication no\nKbdInteractiveAuthentication no\n" \
  > /etc/ssh/sshd_config.d/99-hardening.conf
sshd -t && systemctl reload ssh
```

> W razie utraty klucza: panel Linode → serwer → **Launch LISH Console** (tam logowanie hasłem
> roota działa zawsze).
>
> Ostrzeżenia `perl: warning: Setting locale failed` przy poleceniach przez ssh znikną po
> `locale-gen pl_PL.UTF-8`.

### 2c. Firewall, automatyczne aktualizacje bezpieczeństwa, fail2ban

```bash
sudo apt install -y ufw fail2ban unattended-upgrades
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp          # HTTP i HTTPS
sudo ufw enable
sudo dpkg-reconfigure -plow unattended-upgrades    # odpowiedz "Yes"
```

### 2d. Swap (koniecznie na Nanode 1 GB, na 2 GB nie zaszkodzi)

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### 2e. Pakiety

```bash
sudo apt install -y python3 python3-venv python3-dev build-essential libpq-dev \
  nginx postgresql postgresql-contrib git certbot python3-certbot-nginx curl
python3 --version     # 3.12.x
```

> Node.js **nie jest potrzebny**: Tailwind CSS budowany jest samodzielnym programem, który
> `manage.py tailwind build` sam pobiera.

---

## 3. Użytkownik systemowy `pfm`

Aplikacja działa na osobnym koncie bez uprawnień sudo.

```bash
sudo adduser --disabled-password --gecos "" pfm

# Nginx (użytkownik www-data) musi móc wejść do katalogu z wgranymi zdjęciami (media)
sudo chmod 711 /home/pfm
```

---

## 4. Baza PostgreSQL

Jedna baza, w niej dwa schematy: `cms` (strony, zdjęcia, konta zarządu) i `federation`
(zawodnicy, kluby, turnieje, zapisy, rankingi). **Schematy aplikacja zakłada sama**, wystarczy,
że użytkownik bazy jest jej właścicielem.

```bash
sudo -u postgres psql
```

```sql
CREATE USER pfm_user WITH PASSWORD 'SILNE_HASLO';
ALTER ROLE pfm_user SET client_encoding TO 'utf8';
ALTER ROLE pfm_user SET timezone TO 'UTC';
CREATE DATABASE pfm_db OWNER pfm_user;
\q
```

> Hasło wygenerujesz np. tak: `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`.
> Jeśli w haśle są znaki `@ : / ? #`, w `DATABASE_URL` trzeba je zakodować (np. `@` → `%40`),
> dlatego najprościej użyć hasła z powyższego polecenia.

---

## 5. Kod z GitHuba

```bash
sudo -iu pfm                   # od teraz pracujesz jako pfm

git clone https://github.com/mateuszwwwrobel/molkky-website.git app
cd app
```

---

## 6. Środowisko Pythona i plik `.env`

```bash
cd ~/app
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 5a. Plik `.env`

```bash
cp .env.example .env
chmod 600 .env
nano .env
```

Uzupełnij:

```env
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_SECRET_KEY=wklej-losowy-ciag
DJANGO_ALLOWED_HOSTS=nowa.molkky.pl
WAGTAILADMIN_BASE_URL=https://nowa.molkky.pl

DATABASE_URL=postgres://pfm_user:SILNE_HASLO@localhost:5432/pfm_db

# Na start, bez serwera pocztowego, maile trafią do logów (journalctl):
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
# Docelowo skrzynka Microsoft 365 federacji (SMTP z TLS):
# EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
# EMAIL_HOST=smtp.office365.com
# EMAIL_PORT=587
# EMAIL_HOST_USER=zawody@molkky.pl
# EMAIL_HOST_PASSWORD=...
DEFAULT_FROM_EMAIL=PFM <no-reply@molkky.pl>
# Zapisy na turnieje: odpowiedzi drużyn trafiają na ten adres, a o nowych zgłoszeniach
# powiadamiane są adresy z listy (po przecinku):
# REGISTRATION_REPLY_TO=zawody@molkky.pl
# REGISTRATION_NOTIFY_EMAILS=zarzad@molkky.pl
```

> **Microsoft 365:** w centrum administracyjnym M365 trzeba włączyć dla tej skrzynki
> „Uwierzytelniony SMTP” (Authenticated SMTP), a `DEFAULT_FROM_EMAIL` musi mieć ten sam adres co
> `EMAIL_HOST_USER` (albo adres, do którego skrzynka ma uprawnienie „Wyślij jako”). Przy włączonym MFA
> użyj hasła aplikacji. Test po restarcie:
> ```bash
> python manage.py sendtestemail twoj@adres.pl
> ```

> **DJANGO_SECRET_KEY** wygeneruj:
> ```bash
> python3 -c "import secrets; print(secrets.token_urlsafe(50))"
> ```

`manage.py` i Gunicorn same wczytują ten plik, nie trzeba niczego zmieniać w `settings`.

---

## 7. Migracje, CSS, pliki statyczne, konto administratora

```bash
cd ~/app
source .venv/bin/activate

python manage.py migrate_all                 # obie bazy + grupa uprawnień "Zarząd PFM"
python manage.py tailwind build              # buduje assets/css/tailwind.css
python manage.py collectstatic --noinput     # zbiera statyki do staticfiles/
mkdir -p media                               # tu trafią zdjęcia wgrane w CMS
python manage.py check --deploy              # szybki test konfiguracji
```

**Treść startowa.** Na razie (zgodnie z ustaleniami) stronę wypełniamy danymi demonstracyjnymi.
To komplet stron (PL i EN), zawodnicy, kluby, turnieje i rankingi:

```bash
python manage.py seed_demo --no-users
```

> `--no-users` jest ważne: bez tego powstałyby konta demo z hasłami `admin` / `zarzad2026`.
> Gdy będą prawdziwe dane, demo można wyczyścić z panelu albo ustawić bazę od nowa.

**Konto administratora** (Twoje):

```bash
python manage.py createsuperuser             # loguje się adresem e-mail
```

Wyjdź z użytkownika `pfm`:

```bash
exit
```

---

## 8. Gunicorn jako usługa systemd

Gunicorn słucha tylko lokalnie (`127.0.0.1:8010`), z zewnątrz dostępny jest wyłącznie Nginx.

```bash
sudo nano /etc/systemd/system/pfm-web.service
```

```ini
[Unit]
Description=Strona PFM (Django + Wagtail)
After=network.target postgresql.service

[Service]
User=pfm
Group=pfm
WorkingDirectory=/home/pfm/app
ExecStart=/home/pfm/app/.venv/bin/gunicorn \
    --workers 3 \
    --bind 127.0.0.1:8010 \
    --access-logfile - \
    config.wsgi:application
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now pfm-web
sudo systemctl status pfm-web

# Test bez Nginx – powinno zwrócić 200:
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: nowa.molkky.pl" -H "X-Forwarded-Proto: https" http://127.0.0.1:8010/
```

> 3 workery na Linode 2 GB; na Nanode 1 GB zmień na `--workers 2`.

---

## 9. Nginx

```bash
sudo nano /etc/nginx/sites-available/pfm
```

```nginx
server {
    listen 80;
    server_name nowa.molkky.pl;

    # Zdjęcia i dokumenty wgrywane w panelu (domyślny limit Nginx to tylko 1 MB)
    client_max_body_size 20M;

    # Pliki wgrane w CMS (zdjęcia, PDF-y)
    location /media/ {
        alias /home/pfm/app/media/;
        expires 30d;
    }

    # Wszystko inne (także /static/ – serwuje je WhiteNoise) → Gunicorn
    location / {
        proxy_pass http://127.0.0.1:8010;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/pfm /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default      # domyślna strona "Welcome to nginx"
sudo nginx -t
sudo systemctl reload nginx
```

Sprawdź firewall:

```bash
sudo ufw status                # powinno być: OpenSSH, 80,443/tcp
```

---

## 10. DNS

U rejestratora domeny `molkky.pl` dodaj rekord:

| Typ | Nazwa | Wartość        | TTL  |
|-----|-------|----------------|------|
| A   | nowa  | 172.105.10.20 | auto |

Sprawdź (może potrwać od kilku minut do kilku godzin):

```bash
dig +short nowa.molkky.pl      # powinien pokazać IP serwera
```

---

## 11. HTTPS (Let's Encrypt)

```bash
sudo certbot --nginx -d nowa.molkky.pl -m twoj@email.pl --agree-tos --redirect
```

Certbot zapyta o e-mail i zgodę na warunki, sam doda certyfikat i przekierowanie HTTP → HTTPS.
Odnawianie działa automatycznie (`sudo certbot renew --dry-run` – test).

> Logowanie do panelu działa **tylko przez HTTPS** (bezpieczne ciasteczka). Przed krokiem 10
> stronę obejrzysz po HTTP, ale do `/admin/` zalogujesz się dopiero po certyfikacie.

---

## 12. Pierwsze kroki w panelu

- Panel CMS: `https://nowa.molkky.pl/admin/` (logowanie e-mailem).
- **Konta dla zarządu**: Ustawienia → Użytkownicy → Dodaj użytkownika. Przypisz grupę
  **„Zarząd PFM”** (bez zaznaczania „administrator”). Członek zarządu może edytować strony,
  aktualności, zawodników, turnieje, zapisy i składki, ale nie zarządza kontami.
- **Dane kontaktowe i social media**: Ustawienia → Ustawienia strony.
- Zapisy na turnieje: menu **Federacja → Zgłoszenia**.

---

## 13. Aktualizacja aplikacji (nowa wersja)

```bash
sudo -iu pfm
cd ~/app
source .venv/bin/activate

git pull
pip install -r requirements.txt
python manage.py migrate_all
python manage.py tailwind build
python manage.py collectstatic --noinput
exit

sudo systemctl restart pfm-web
```

Tłumaczenia (`locale/*.mo`) są w repozytorium, nie trzeba ich kompilować na serwerze.

---

## 14. Kopie zapasowe

Baza (obie części naraz) i wgrane pliki. Raz dziennie przez cron użytkownika `pfm`:

```bash
sudo -iu pfm
mkdir -p ~/backups
crontab -e
```

```cron
# 3:30 – kopia bazy i plików, trzymamy 14 dni
30 3 * * * pg_dump "$(grep ^DATABASE_URL= ~/app/.env | cut -d= -f2-)" -Fc -f ~/backups/pfm-$(date +\%F).dump && tar czf ~/backups/media-$(date +\%F).tgz -C ~/app media && find ~/backups -mtime +14 -delete
```

W tym samym crontabie codzienne przeliczenie rankingów: w rankingu kroczącym (PRM) turnieje
wypadają po roku także wtedy, gdy nikt nic nie wgrywa:

```cron
# 0:05 – przeliczenie rankingów (wypadanie starych turniejów z PRM)
5 0 * * * cd ~/app && .venv/bin/python manage.py recalculate_rankings > /dev/null
```

Przywrócenie bazy: `pg_restore --clean -d "$DATABASE_URL" plik.dump`.

> Linode Backups (krok 1) kopiują cały serwer. Te zrzuty pozwalają dodatkowo odtworzyć samą
> bazę z wybranego dnia. Co jakiś czas skopiuj `~/backups` poza serwer, np. na swój komputer:
> `rsync -av root@172.105.10.20:/home/pfm/backups/ ./pfm-backups/`.

---

## Przełączenie na molkky.pl

Gdy nowa strona jest gotowa:

1. W `.env`: `DJANGO_ALLOWED_HOSTS=molkky.pl,www.molkky.pl,nowa.molkky.pl` i
   `WAGTAILADMIN_BASE_URL=https://molkky.pl`, potem `sudo systemctl restart pfm-web`.
2. W `/etc/nginx/sites-available/pfm`: `server_name molkky.pl www.molkky.pl nowa.molkky.pl;`,
   potem `sudo nginx -t && sudo systemctl reload nginx`.
3. W DNS: rekordy **A** dla `@` i `www` → IP serwera (zamiast obecnego hostingu WordPressa).
4. Po propagacji DNS: `sudo certbot --nginx -d molkky.pl -d www.molkky.pl -d nowa.molkky.pl`.

> Przed przełączeniem zrób eksport z WordPressa (treści, zdjęcia), żeby nic nie przepadło.

---

## Podsumowanie architektury

```
Internet (HTTPS:443)
       │
    Nginx  ── server_name nowa.molkky.pl
    ├── /media/*  → /home/pfm/app/media/   (zdjęcia z CMS)
    └── /*        → Gunicorn 127.0.0.1:8010 (usługa pfm-web)
                      │  Django + Wagtail, /static/ przez WhiteNoise
                      ▼
                PostgreSQL: baza pfm_db
                ├── schemat cms         (strony, zdjęcia, konta zarządu)
                └── schemat federation  (zawodnicy, turnieje, zapisy, rankingi)
```

---

## Przydatne komendy

```bash
# Restart / status / logi strony
sudo systemctl restart pfm-web
sudo systemctl status pfm-web
sudo journalctl -u pfm-web -f

# Logi Nginx
sudo tail -f /var/log/nginx/error.log

# Konsola Django na serwerze
sudo -iu pfm
cd ~/app && source .venv/bin/activate
python manage.py shell

# Przeliczenie wszystkich rankingów ręcznie
python manage.py shell -c "from apps.rankings.services import recalculate_all; recalculate_all()"
```

## Gdy coś nie działa

| Objaw | Co sprawdzić |
|-------|--------------|
| 502 Bad Gateway | `sudo systemctl status pfm-web`, `sudo journalctl -u pfm-web -n 50` |
| 400 Bad Request | domena nie jest w `DJANGO_ALLOWED_HOSTS` w `.env` (po zmianie: restart `pfm-web`) |
| Strona bez stylów | czy były `tailwind build` i `collectstatic`, potem restart `pfm-web` |
| Brak zdjęć (403/404) | `sudo chmod 711 /home/pfm`, ścieżka `alias` w Nginx |
| „413 Request Entity Too Large” przy wgrywaniu | `client_max_body_size` w Nginx |
| Nie da się zalogować do panelu | wejdź przez `https://` (po kroku 10) |
| Błąd „permission denied for database” | baza musi należeć do `pfm_user` (`CREATE DATABASE … OWNER pfm_user`) |
