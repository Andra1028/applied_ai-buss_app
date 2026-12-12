# 24B Cluj — colectare și estimare a sosirii

Patru servicii Docker folosesc aceeași bază SQLite în `data/`: `collector` urmărește individual vehiculele 24B, `synthetic` generează observații compatibile, `trainer` antrenează un model CPU, iar `web` afișează estimări. Codul este un prototip de cercetare: nu există încă o evaluare pe date reale.

## Pornire

1. Instalează Docker Desktop și pornește motorul Linux. Copiază configurația: `Copy-Item .env.example .env` în PowerShell sau `cp .env.example .env` pe Linux.
2. În `.env`, completează `TRANZY_API_KEY` și `TRANZY_AGENCY_ID` pentru CTP Cluj. Cheia trebuie obținută de la Tranzy. Verifică identificatorul agenției în răspunsul API. Nu comite `.env`.
3. Rulează `docker compose up --build -d collector web` și urmărește `docker compose logs -f collector`. Deschide http://127.0.0.1:8080. La prima pornire se descarcă GTFS-ul oficial; sunt importate doar cursele și stațiile 24B. Un fișier local poate fi folosit prin `GTFS_PATH=/data/CLUJ.zip` după plasarea lui în `data/`.
4. După acumularea a cel puțin cinci curse și 50 de exemple cu sosiri observate: `docker compose run --rm -e MODEL_LABEL=model_1.0 trainer`. Modelul și raportul JSON sunt salvate în `data/models/`. Setează același `MODEL_LABEL` în `.env` și rulează `docker compose up -d --force-recreate web`.

Pentru o reantrenare săptămânală, lansează aceeași comandă cu o etichetă nouă, de exemplu `docker compose run --rm -e MODEL_LABEL=model_1.1 trainer`. Procesul nu este programat automat; poate fi lansat din Task Scheduler sau cron. Se folosesc toate datele reale colectate până în acel moment; etichetele existente nu sunt suprascrise. Verifică raportul și modifică `MODEL_LABEL` în `.env`, apoi recreează serviciul web ca mai sus. Datele persistă după oprirea containerelor; evită ștergerea directorului `data/`.

## Date sintetice

`docker compose run --rm synthetic` generează curse sintetice pe stațiile reale din GTFS. `docker compose run --rm -e DATA_SOURCE=synthetic -e MODEL_LABEL=synthetic_1 trainer` le folosește pentru testarea pipeline-ului. `DATA_SOURCE` separă strict datele; modelul sintetic nu trebuie considerat valid pentru public. Interfața marchează un asemenea model și cere în continuare vehicule reale recente. Variabile opționale: `SYNTHETIC_JOURNEYS`, `SYNTHETIC_DAYS`, `SYNTHETIC_SEED`.

## Format și metodă

Tabela `observations` are aceeași schemă pentru ambele surse: `source`, `vehicle_id`, `journey_id`, `trip_id`, `observed_at` UTC, latitudine/longitudine, `elapsed_s`, `distance_m`, viteză, stația și secvența cea mai apropiată, distanța până la ea, ziua săptămânii (luni=0) și ora locală, plus câmpurile opționale `temperature_c` și `precipitation_mm`. Vremea nu este încă importată, deci câmpurile sunt NULL. Distanța este suma segmentelor GPS în linie dreaptă, iar timpul și distanța pornesc de la prima poziție observată, nu neapărat de la capătul traseului. O pauză peste 30 de minute, schimbarea cursei sau un salt GPS implauzibil începe un nou segment. Pozițiile consecutive identice sunt ignorate per vehicul; astfel, staționarea lungă poate face ca poziția afișată să expire.

Regula de etichetare implicită consideră sosirea la prima poziție aflată la maximum 50 m de stație; eticheta este diferența dintre această oră și o observație anterioară din aceeași cursă. Raportul include și numărul de exemple la 100 m (sau 30 m dacă raza principală este 100 m), ca analiză preliminară de sensibilitate. Nu interpolează sosiri ratate între două sondaje. Modelul gradient boosting estimează secunde rămase folosind distanța față de stație, progresul și ora; raportul compară MAE cu o mediană constantă pe un set de test ulterior în timp, separat pe curse. Aceasta nu reprezintă comparația cu orarul, nici o evaluare Chronos-2.

Colectorul acceptă doar `trip_id` din GTFS 24B. Nu este garantat că identificatorii GTFS și Tranzy coincid: dacă nu coincid, colectorul va afișa zero înregistrări și este necesară o mapare verificată cu date reale, nu presupusă. Verifică și structura efectivă a răspunsului Tranzy, timestampul cu fus orar și unitatea vitezei cu cheia proprie. Interfața folosește doar ultima poziție reală a fiecărui vehicul, dacă este mai recentă decât `MAX_POSITION_AGE_SECONDS`, și estimează doar stații considerate înaintea poziției sale; metoda celei mai apropiate stații poate greși în intersecții sau pe trasee care se suprapun. Datele GPS sintetice interpolează drept între stații și nu simulează trafic real; scorurile sintetice nu măsoară performanța operațională. Nu există integrare cu vremea sau evenimentele, dar acestea pot fi adăugate ulterior folosind doar informația disponibilă la momentul predicției.

Surse: [CTP open data](https://ctpcj.ro/index.php/ro/despre-noi/open-data), [Tranzy API](https://api.tranzy.ai/v1/opendata), [GTFS Cluj](https://external.gtfs.ro/cluj/CLUJ.zip), [exemplu Tranzy Stats](https://github.com/horace42/tranzy-stats).

## Scripturi PowerShell

Din directorul proiectului, dupa configurarea `.env` si pornirea Docker Desktop:

```powershell
.\start-collector.ps1                 # porneste colectorul in fundal
.\start-collector.ps1 -FollowLogs     # porneste si urmareste logurile
.\stop-collector.ps1                  # opreste explicit colectorul
.\generate-synthetic.ps1              # 200 de curse sintetice
.\generate-synthetic.ps1 -Journeys 100 -Days 14 -Seed 42
.\train-model.ps1 -Source synthetic -Label synthetic_1
.\train-model.ps1 -Source real -Label model_1.0 -ArrivalRadius 50
.\run-app.ps1 -ModelLabel model_1.0  # porneste colectorul si interfata cu modelul ales
```

Scripturile folosesc automat directorul proiectului si reconstruieste imaginea la nevoie. `-ArrivalRadius` este in metri. Foloseste o eticheta noua la fiecare antrenare; dupa verificarea raportului, configureaza eticheta in `.env` si ruleaza `docker compose up -d --force-recreate web`. Datele sintetice sunt generate folosind statiile din GTFS si raman separate de datele reale.

Colectorul pornit cu `start-collector.ps1` ruleaza in fundal si continua dupa inchiderea terminalului. Politica Docker `restart: unless-stopped` il reporneste daca procesul sau Docker se restarteaza. Continua sa ruleze pana la executarea `stop-collector.ps1` sau `docker compose stop collector`.

## Dashboard pentru date reale

`run-app.ps1` porneste si serviciul `analytics`, disponibil la http://127.0.0.1:8081. Dashboardul citeste exclusiv observatiile cu `source=real` din SQLite si se actualizeaza automat la 30 de secunde. Afiseaza numarul de observatii, vehicule si curse detectate, vitezele, distributia pe ore si zile, acoperirea directiilor, vehiculele si statiile cel mai des observate, plus ultimele pozitii acceptate. API-ul agregat este disponibil la `GET /api/analytics`.

## Export CSV al colectorului

Colectorul scrie `data/real_observations.csv` la pornire si dupa fiecare sondare reusita. Fisierul este o imagine completa a observatiilor reale, inclusiv cele deja colectate; este inlocuit atomic, nu adauga duplicate. CSV-ul are antet, codare UTF-8 si virgula ca separator. SQLite ramane sursa de date pentru deduplicare, antrenare si interfata: modificarile facute manual in CSV nu sunt importate in baza. Daca o sondare sau scrierea esueaza, CSV-ul poate ramane in urma; verificati logurile colectorului. Reconstruiti colectorul cu `docker compose up --build -d collector` dupa o actualizare a codului.
