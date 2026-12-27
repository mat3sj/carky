# Čárky

Co se nezapíše, to se nepočítá. Čárky jsou deník denních návyků: kliky, voda, spánek, nehty, nádobí…
Každý si zapne, co chce sledovat, nastaví si vlastní cíle a každý den odškrtává.

## Jak to funguje

- Registrace e-mailem a heslem (s ověřením e-mailu a Cloudflare Turnstile proti botům) nebo přes Google.
  Nový účet schvaluje admin; kdo je schválený v Mr. Paralympia, toho synchronizace schválí sama.
- E-maily (ověření adresy, nové heslo, schválení účtu, upozornění adminům) vypadají jako přihlašovací stránka:
  rám je `templates/emails/layout.html`, jednotlivé e-maily jsou v `templates/account/email/`. Ty od allauth
  přepisují jeho šablony pod stejnými jmény, vlastní posílá `accounts/emails.py`. Každý má i textovou verzi
  a odkazy v nich staví `SITE_URL`. Mr. Paralympia má stejné, jen ve svých barvách.
- Každý vidí jen své záznamy. Admin vidí přehled kohokoli (jen ke čtení, `používání`) a opravuje v Django adminu.
- **Aktivity** jsou společné pro všechny. Kdo přidá novou, má ji zapnutou on, ostatním se ukáže vypnutá
  s cedulkou „Nové“. Duplicity hlídá porovnání názvů bez diakritiky a velikosti písmen.
  Novou aktivitu si autor může nechat jen pro sebe (`Activity.is_private`): ostatní ji nevidí a můžou si založit
  společnou se stejným názvem. Názvy jsou jedinečné mezi společnými a mezi soukromými jednoho autora.
  Autor svou aktivitu přejmenuje, dokud je jen jeho: soukromou kdykoli, společnou, dokud ji nikdo další nezapnul
  a nemá v ní záznam (`Activity.can_be_renamed_by`).
- Nový uživatel dostane zapnutých pět aktivit s `is_default`: spánek, kroky, vodu, sportovní aktivitu a čtení
  (`habits/migrations/0009_catalog_update.py`). Ostatní si zapne sám.
- **Cíle**: aktivita má výchozí cíl, každý si ho může přepsat: alespoň / nejvýše / bez cíle, za den / týden / měsíc.
  Změna platí od dneška, starší dny se dál hodnotí podle cíle, který tehdy platil (`habits.Goal.valid_from`).
  Týdenní a měsíční cíl hodnotí celý týden nebo měsíc podle cíle platného na jeho konci.
- **Můj den** se ukládá sám na pozadí (`static/js/app.js`). Zpětně jde upravit libovolný den,
  včera a dnes jsou na jedno kliknutí. Týdenní a měsíční cíle, které ještě nejsou splněné, ukazuje checklist.
- **Přehled** po týdnech a měsících, po aktivitách nebo po kategoriích. Nic se neukládá, všechno se počítá
  ze záznamů a cílů při každém zobrazení (`habits/progress.py`).
- **Export**: na profilu si každý stáhne všechno, co zapsal, jako `.xlsx` (`habits/export.py`): list po dnech
  (řádek den, sloupec aktivita), všechny záznamy pod sebou, cíle a deník z posilovny.
- **E-mailová shrnutí** (aplikace `summaries`): měsíční, čtvrtletní a roční „Rok v čárkách“. Kalendář nebo mřížka
  roku podle splněných denních cílů, aktivity se srovnáním s minulým obdobím a výsledkem cíle, nejlepší den, série,
  posilovna (rekordy, posun odhadu maxima), Mr. Paralympia a ve čtvrtletí návrh na menší cíl, který se nedaří.
  Počítá se to jako přehled: denní cíle na dnech se záznamem, minimum Mr. Paralympia jako jeden denní cíl.
  - Na profilu si je každý zapne a vypne; výchozí jsou měsíční a roční. Každý e-mail má odkaz (a hlavičku
    `List-Unsubscribe`), kterým se ten druh zruší jedním kliknutím, i bez přihlášení.
  - Posílá je worker `carky-sync` jednou za hodinu, od 7:00 prvního dne po skončení měsíce, čtvrtletí nebo roku
    a ještě týden potom (`summaries.models.SentSummary` hlídá, aby šlo každé jen jednou). Když jich vyjde víc na
    jeden den (1. ledna), přijde jen to největší. Kdo za období nic nezapsal, nedostane nic.
  - Ukázka komukoli: `python manage.py send_summaries --user anna@example.cz --kind month [--date 2027-03-01]
    [--to kam@example.cz]`.
- Čeština je výchozí, angličtinu si uživatel přepne ručně. Aktivita bez anglického názvu se ukáže česky.
- Výchozí aktivity a cíle zakládá datová migrace `habits/migrations/0002_default_activities.py`.

## Tréninkový deník do posilovny

Aplikace `gym`, oddělená od aktivit: u posilovny se zapisují série (váha × opakování) a důležité je, jestli zvedáš
víc než minule, ne denní součet.

- **Cviky** jsou společné jako aktivity (32 výchozích v `gym/migrations/0002_default_exercises.py`, nové přidá kdokoli).
  Každý cvik má partii a druh: váha × opakování, vlastní váha (opakování, případně + kg zátěže), nebo čas.
- **Trénink** je jeden na den (`gym.Workout`): série v pořadí, jak se cvičily, a poznámka. Nový cvik se předvyplní
  první sérií z minula, „+ série“ zkopíruje poslední sérii, prázdný den nabídne zopakovat minulý trénink.
- Stránka si trénink skládá sama a posílá ho na pozadí celý (`gym/forms.py`, `static/js/app.js`). Co server ještě
  nemá, drží v prohlížeči (`localStorage`) a pošle, až bude signál, i po zavření a novém otevření stránky.
  Rozpracovaná verze se vrátí jen na tu verzi tréninku, ze které vznikla, nikdy přes změny z jiného zařízení.
- **Napojení na čárky**: aktivita Posilovna (`Activity.is_gym_log`) se odškrtává sama ve dnech s tréninkem, takže
  cíl „2× týdně“, checklist i přehled fungují jako u jiných aktivit. Kdo má Posilovnu zapnutou, vidí deník v menu.
- **Stránka cviku**: historie, rekordy a graf vývoje. U cviků se závažím se porovnává odhad 1RM podle Epleyho vzorce,
  váha × (1 + opakování / 30); u vlastní váhy opakování, u času sekundy.
- Cviky z deníku se do Mr. Paralympia nepočítají (shyby se zátěží nejsou shyby bez ní).

## Synchronizace s Mr. Paralympia

Worker `sync` (`python manage.py sync_paralympia --forever`) se každou minutu ptá API Mr. Paralympia
(`/api/sync/`) a páruje uživatele podle e-mailu. Synchronizují se aktivity s vyplněným `paralympia_key`
(kliky, dřepy, běh, plavání, protahování a další) a jen u hráčů, kteří mají ve výzvě zaplaceno.

- U každé buňky (uživatel, cvik, den) si Čárky pamatují hodnotu, na které se obě aplikace shodly naposledy
  (`Record.synced_value`). Změna na jedné straně se propíše na druhou, když se změnily obě, vyhrává Mr. Paralympia.
- Do Mr. Paralympia jdou jen dny, které tam ještě nejsou zamčené. Starší změny zůstanou jen v Čárkách.
- Každá šedesátá synchronizace (jednou za hodinu) projde celou výzvu, ne jen otevřené dny.
  Ručně: `python manage.py sync_paralympia --all-days`.
- Rozcvička před startem se synchronizuje, dokud jsou její dny v Mr. Paralympia otevřené. Průchod celou výzvou
  ale začíná až startem: starší dny můžou patřit předchozí výzvě, kterou API už nevrací.

Hráč Mr. Paralympia zapisuje jeho cviky podle jeho pravidel, ve dnech výzvy (od startu do konce):

- Místo vlastních cílů těch cviků platí jeden denní cíl: minimum bodů z Mr. Paralympia. Body za kus nebo
  za km, jednotky, start, konec a zamykání dnů posílá API, synchronizace je ukládá do `habits.Challenge`
  a `Activity.paralympia_points`.
- Opakování, metry, sekundy a minuty se zapisují celé, kilometry na jedno desetinné místo (u cviků
  s `paralympia_key` pro všechny).
- Den, který Mr. Paralympia zamkl, jde v Čárkách u jeho cviků jen číst.
- Jeho cviky má hráč zapnuté všechny, protože se mu body sčítají ze všech. Synchronizace mu je zapne, jakmile
  se do výzvy přidá, a taky každý cvik, který výzva přidá později. Po konci výzvy zůstanou zapnuté, vypne si je sám.
- Cvik, který nedělá (třeba plavání), si hráč vypnutím skryje (`Activity.hidden_by`) a synchronizace mu ho
  už nezapne. Body se mu z něj počítají dál: co zapíše v Mr. Paralympia, se stáhne a v den se záznamem se cvik
  ukáže i v jeho dni.

Zapíná se vyplněním `PARALYMPIA_URL` a `PARALYMPIA_SYNC_TOKEN` (stejná hodnota jako `SYNC_TOKEN` v Mr. Paralympia).

## Lokální vývoj

Potřebuješ Python 3.13 a `gettext` (kvůli překladům).

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1
python manage.py compilemessages
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
python manage.py test
```

Bez `POSTGRES_DB` běží na SQLite, bez `EMAIL_HOST_USER` se e-maily vypisují do konzole,
bez Turnstile klíčů se ochrana proti botům přeskočí a bez `PARALYMPIA_URL` se nesynchronizuje.

Po změně textů:

```bash
python manage.py makemessages -l cs -l en --ignore='*/migrations/*' --ignore='.venv/*'
python manage.py compilemessages
```

## Nasazení na DigitalOcean

Běží na stejném dropletu (`207.154.251.240`) jako Mr. Paralympia a Zpěvník, za společným Caddy
v `/srv/edge` (viz README Mr. Paralympia). Aplikace poslouchá jen na `127.0.0.1:8003`.

Vlastní Postgres nemá: kvůli paměti používá ten z Mr. Paralympia (databáze a uživatel `carky`).
Kontejnery se proto připojují do sítě `mr_paralympia_default`, kde je jeho Postgres pod jménem `db`.
Služby se jmenují `carky` a `carky-sync`, protože jméno `web` v té síti patří Djangu Mr. Paralympia.
Než se v Mr. Paralympia spustí `docker compose down`, je potřeba zastavit Čárky (`docker compose stop`),
jinak síť nejde smazat.

1. Databáze, jednou (heslo pak patří do `.env` jako `POSTGRES_PASSWORD`):

   ```bash
   cd /srv/mr_paralympia
   docker compose exec -T db psql -U paralympia -d paralympia \
     -c "CREATE ROLE carky LOGIN PASSWORD '<heslo>'" -c "CREATE DATABASE carky OWNER carky"
   ```

2. Kód se na droplet nahrává z počítače přes rsync, `.env` na serveru zůstává:

   ```bash
   rsync -av --delete --exclude .git --exclude .venv --exclude .env --exclude db.sqlite3 \
     --exclude __pycache__ --exclude .idea --exclude '*.mo' --exclude staticfiles \
     ./ root@207.154.251.240:/srv/carky/
   ssh root@207.154.251.240 'cd /srv/carky && docker compose up -d --build'
   ```

   Poprvé ještě `cp .env.example .env` (a vyplnit) a admin:
   `docker compose exec carky python manage.py createsuperuser`.

3. V `/srv/edge/Caddyfile` je blok

   ```
   carky.mat3s.cz {
       reverse_proxy 127.0.0.1:8003
   }
   ```

   a po změně stačí `cd /srv/edge && docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile`.

4. Google OAuth klient má redirect URI `https://carky.mat3s.cz/accounts/google/login/callback/`.
5. Zálohy databáze dělá každou noc `backup.sh` z repa `mat3s.cz` do `/srv/backups/carky/`.
