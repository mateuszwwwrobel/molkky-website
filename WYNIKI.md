# Wgrywanie wyników turnieju

Instrukcja dla członków zarządu: jak przygotować plik Excel z wynikami i wgrać go do CMS.
Po zapisaniu wyników rankingi przeliczają się same, a zawodnicy widzą turniej na swoich profilach.

## 1. Przed wgraniem: ustawienia turnieju

W CMS: **Federacja → Turnieje** → wybierz turniej i sprawdź:

| Pole | Po co |
|---|---|
| **Format** (singiel / debel / trójki / drużyny 4+) | od niego zależy tabela punktów i oczekiwana liczba zawodników w wierszu |
| **Kategoria** | „Liga lokalna” – w rankingu liczy się tylko najlepsza liga zawodnika |
| **Rankingi** | do których rankingów turniej się liczy (np. Polski Ranking Mölkky, Road to Masters) |
| **Skrót** | nagłówek kolumny w tabeli rankingu, np. `GP6 2026` (puste = nazwa + rok) |
| **Cykl** | dla turniejów rozgrywanych co roku, np. `GP1`, `IMP`, `DHMP`, `MM` – ten sam dla każdej edycji. W PRM (ranking kroczący) nowa edycja zastępuje poprzednią. Puste = turniej jednorazowy, liczy się w PRM przez rok |
| **Mnożnik rankingowy** | ×1,5 (mistrzostwa), ×1,0, ×0,5, ×0,25 – zgodnie z regulaminem |
| **Opublikowany** | nieopublikowany turniej nie liczy się do rankingu |

Te pola można zmienić także po wgraniu wyników – rankingi przeliczą się przy zapisie turnieju.

## 2. Jak ma wyglądać plik

- Format **.xlsx** (Excel, LibreOffice, Arkusze Google → *Pobierz → .xlsx*). Plik CSV nie zadziała.
- Liczy się tylko **pierwszy arkusz**.
- **Pierwszy wiersz to nagłówki** (może go poprzedzać tytuł – nagłówki są szukane w pierwszych 10 wierszach).
- **Jeden wiersz = jedna drużyna** (w singlu: jeden zawodnik).

Najprościej zacząć od wzoru: na ekranie importu kliknij **Pobierz wzór pliku Excel** – po wybraniu
turnieju wzór ma od razu tyle kolumn zawodników, ile wymaga format.

### Kolumny

| Nagłówek | Wymagana | Zawartość |
|---|---|---|
| `Miejsce` | tak | `1`, `2.`, a przy miejscach ex aequo np. `5-8` (wtedy liczy się 5. miejsce) |
| `Nazwa drużyny` | nie | dowolna nazwa, pokazywana przy wyniku |
| `Zawodnik 1`, `Zawodnik 2`, … | tak | **imię i nazwisko**, jedna osoba w komórce |

Nagłówki rozpoznawane są po słowach (wielkość liter nie ma znaczenia), więc zadziałają też np.
`Poz.`, `Drużyna`, `Gracz 1`, `Imię i nazwisko` albo angielskie `Place`, `Team`, `Player 1`.
Zamiast kilku kolumn zawodników można wpisać wszystkich w jednej komórce, rozdzielając przecinkami:
`Jan Kowalski, Anna Nowak`.

### Przykład (debel)

| Miejsce | Nazwa drużyny | Zawodnik 1 | Zawodnik 2 |
|---|---|---|---|
| 1 | Kije i Kręgle | Kamil Sajkowski | Anna Nowak |
| 2 | | Jan Kowalski | Piotr Wiśniewski |
| 3 | Mölkky Gdańsk | Ewa Zielińska | Tomasz Lewandowski |
| 5-8 | | Marta Wójcik | Adam Kamiński |

### Na co uważać

- **Imię i nazwisko dokładnie jak w rejestrze zawodników** (Federacja → Zawodnicy). Zawodnicy są
  dopasowywani po imieniu i nazwisku – literówka („Kamil Sajkowsky”) założy nowego zawodnika
  zamiast dopisać wynik istniejącemu. Podgląd ostrzega o takich przypadkach.
- Najpierw imię, potem nazwisko. Wszystko po pierwszym słowie traktowane jest jako nazwisko
  (`Anna Maria Nowak` → imię „Anna”, nazwisko „Maria Nowak”) – osoby z dwoma imionami wpisuj tak,
  jak są w rejestrze.
- Polskie znaki są w porządku; wielkość liter nie ma znaczenia przy dopasowaniu.
- Puste wiersze są pomijane. Wiersz z miejscem, ale bez zawodników, to błąd.
- Wpisz **wszystkie** drużyny, nie tylko podium – punkty rankingowe dostaje każde miejsce.

## 3. Wgrywanie

1. CMS → **Federacja → Import wyników** (albo na liście turniejów przy turnieju:
   **Importuj wyniki (Excel)** – wtedy turniej jest już wybrany).
2. Wybierz turniej i plik, kliknij **Pokaż podgląd**. Nic jeszcze nie jest zapisywane.
3. Sprawdź podgląd:
   - format, mnożnik i rankingi turnieju,
   - punkty rankingowe przy każdym miejscu,
   - oznaczenia przy zawodnikach: **nowy** (nie ma go w rejestrze – zostanie dodany) oraz
     „czy chodziło o: …?”, gdy w rejestrze jest podobne nazwisko – to prawie zawsze literówka,
   - **imiennik** – w rejestrze jest kilku zawodników o tym imieniu i nazwisku; wynik trafi do
     pierwszego z nich (sprawdź w rejestrze, czy to właściwa osoba),
   - ostrzeżenia na górze: zła liczba zawodników w drużynie, ta sama osoba dwa razy, brak nazwiska,
     kilku zawodników o tym samym imieniu i nazwisku.
4. Jeśli coś jest nie tak – popraw plik i **Wybierz inny plik**.
5. Kliknij **Zapisz wyniki i przelicz rankingi**.

Gotowe: wyniki są na stronie turnieju, na profilach zawodników, a rankingi są przeliczone.

## Poprawki

Ponowne wgranie pliku dla tego samego turnieju **zastępuje** wszystkie jego wyniki – żeby poprawić
błąd, popraw plik i wgraj go jeszcze raz. Pojedynczy wynik można też zmienić ręcznie w edycji turnieju
(sekcja wyników).

Jeśli przez literówkę powstał zbędny zawodnik: popraw plik, wgraj ponownie, a potem usuń
niepotrzebnego zawodnika w **Federacja → Zawodnicy**.

## Ranking kroczący (PRM)

PRM liczy się zgodnie z regulaminem:

- turniej z **cyklem** liczy się do czasu wgrania wyników jego kolejnej edycji (np. GP1 2027 zastępuje GP1 2026),
- jeśli kolejnej edycji nie ma w kalendarzu turniejów, poprzednia wypada rok po rozegraniu –
  dlatego **dodawaj turnieje do kalendarza z ustawionym cyklem**, gdy tylko znany jest termin,
- turniej **bez cyklu** liczy się przez rok.

Turnieje, które wypadły, znikają z tabeli PRM, ale zostają w historii zawodników. Road to Masters
jest rankingiem sezonowym – liczą się w nim wszystkie przypisane turnieje.

## Jak liczone są punkty

Według regulaminu rankingu PFM (22.01.2026): punkty za miejsce z tabeli dla danego formatu ×
mnożnik turnieju, połówki zaokrąglane w górę. W rankingu z lig lokalnych liczy się tylko najlepsza.
Przy równej liczbie punktów decyduje najlepszy pojedynczy wynik, potem drugi najlepszy itd.
