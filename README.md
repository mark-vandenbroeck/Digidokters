# Digidokters Platform — Technische Documentatie

Dit project is een webgebaseerd registratie- en planningsplatform voor **Digidokters** (vrijwilligers die burgers helpen met digitale vragen). Het is ontworpen als een multi-tenant applicatie waarmee verschillende gemeentes of organisaties hun eigen geïsoleerde werkomgeving hebben voor de registratie van bezoeken, planning in de agenda, en uitgebreide rapportage.

---

## 🚀 Technologie Stack

*   **Backend:** Python 3.12, Flask (Webframework)
*   **Database ORM:** SQLAlchemy met Flask-SQLAlchemy
*   **Database Migraties:** Alembic met Flask-Migrate
*   **Authentication:** Flask-Login
*   **Beveiliging & Rate Limiting:** Flask-Limiter, CSRF-beveiliging en Secure Session cookies
*   **Frontend:** HTML5, CSS3 (Vanilla CSS), Bootstrap 5.3 (Styling), Bootstrap Icons, en Chart.js (Visualisaties)
*   **Deployment:** Render.com (PostgreSQL database & Flask Web Service)

---

## 🛠️ Architectuur & Multi-tenancy

Het platform is opgebouwd rond een **shared-database, shared-schema multi-tenant model**:
*   Elke tabel (behalve het globale platformbeheer) bevat een kolom `organisatie_id` om data tussen verschillende steden/organisaties te isoleren.
*   Bij het inloggen of via een subdomein-resolver wordt de actieve organisatie vastgesteld en in de Flask-sessie opgeslagen.
*   Alle database-queries worden gefilterd op basis van de actieve `organisatie_id` om strikte data-isolatie te garanderen.
*   Bestandsopslagen (zoals documenten en importlogbestanden) zijn eveneens gescopeerd aan de actieve `organisatie_id` om cross-tenant toegang (IDOR) te voorkomen.

### Belangrijkste tabellen en datamodel:
1.  **Organisaties (`organisaties`):** Beheert de verschillende tenants (bijv. Londerzeel).
2.  **Gebruikers (`users`):** Beheert gebruikers accounts. Gekoppeld aan organisaties via `user_organisaties` met contactgegevens (`telefoonnummer`, `email`), actieve status, laatste activiteit (`laatste_activiteit`) en verplichte wachtwoordwissel (`moet_wachtwoord_wijzigen`).
3.  **Groepen & Rechten (`groups`, `group_permissions`, `user_groups`):** Dynamisch autorisatiemodel per organisatie. Beheert rollen/groepen, permissiematrices per functionele module (`geen`, `lezen`, `schrijven`) en meervoudige lidmaatschappen per gebruiker met "hoogste recht wint" resolutie.
4.  **Functies & Gebruiker-Functies (`functies`, `user_functies`):** Beheert vrijwilligersfuncties (bijv. Digidokter, Digihelper, Lesgever) per organisatie en de toekenning (veel-op-veel) aan gebruikers.
5.  **Genderidentiteiten (`gender_identities`):** Beheert de dynamische lijst van geslachten/genderidentiteiten (standaard 'Man', 'Vrouw') per organisatie.
6.  **Digidokters (`digidokters`):** Vrijwilligers binnen een specifieke organisatie (gekoppeld aan registraties en agenda).
7.  **Registraties (`registrations`):** Registratie van een bezoekerssessie met foreign keys naar digidokter, leeftijdscategorie, toestel, herkomst en geslacht.
8.  **Agenda-items (`agenda_items`):** Geplande sessies met type activiteit, locatie en aanwezige digidokters.
9.  **Mappen (`mappen`):** Hiërarchische mappenstructuur per organisatie met self-referencing `parent_id`.
10. **Documenten (`documenten`):** Bestanden (PDF, Word, OpenDocument Tekst, Excel, Markdown, afbeeldingen, tekst) opgeslagen als binaire data (`LargeBinary`) met versienummering en geïndexeerde tekstinhoud (`tekst_inhoud`).
11. **Herkomst (`herkomst`):** Standaard keuzelijst met herkomstbronnen (bijv. website, mond-tot-mond) per organisatie.
12. **Evaluatieformulieren & Vragen (`evaluatie_formulieren`, `evaluatie_vragen`):** Configureerbare evaluatievragenlijsten gekoppeld aan specifieke activiteitstypes (zoals Digicafé).
13. **Evaluatiereacties & Uitnodigingen (`evaluatie_reacties`, `evaluatie_uitnodigingen`):** Ingezonden antwoorden per sessie en digidokter, inclusief unieke token-gebaseerde e-mailuitnodigingen.
14. **Audit Logs (`audit_logs`):** Centraal logboek voor database-wijzigingen met details over oude en nieuwe waarden.
15. **Feedback & Conversatie (`feedback_items`, `feedback_votes`, `feedback_comments`):** Beheer van gebruikersfeedback ("Voorstel" of "Foutje?"), stemmen met duimpjes (+1/-1), screenshot-opslag, conversatiereacties en beheerderstatus (open/afgesloten).
16. **Vraagcategorieën (`question_categories`):** Centrale lijst van 10 gestandaardiseerde hoofdcategorieën met AI-richtlijnen en actieve status.
17. **Vraagclassificaties (`question_classifications`):** 1-op-1 gekoppeld aan registraties met AI-categorietoewijzing, betrouwbaarheidsscore (zekerheid %), toelichting en handmatige override-auditering.
18. **App Mappen & App Documenten (`app_mappen`, `app_documenten`):** Centrale, platformbrede documentenopslag gedeeld door alle organisaties (zonder `organisatie_id`).
19. **Resultaten (`resultaten`):** Keuzelijst met mogelijke uitkomsten/afloop van een consultatie (bijv. 'Vraag beantwoord', 'Bezoeker komt later terug', 'Bezoeker doorverwezen', 'Vraag onmogelijk te beantwoorden', 'Andere') per organisatie, met koppeling via `resultaat_id` op `registrations`.
20. **Telemetrie & Systeemfoutenlogs (`page_view_stats`, `system_error_logs`):** Geaggregeerde statistieken van pagina- en endpointgebruik per dag en organisatie (`page_view_stats`), en een centraal foutenlogboek (`system_error_logs`) voor HTTP 500-fouten, mislukte inlogpogingen en rate-limit overschrijdingen met stacktraces, IP-adressen en oplosstatus.
21. **Deelnemers (`deelnemers`, `agenda_item_deelnemers`):** Beheer van geregistreerde deelnemers aan activiteiten per organisatie met naam, postcode, leeftijdscategorie (FK naar `age_categories.id`) en toestel (FK naar `devices.id`), gekoppeld aan agenda-items van activiteitstypes met de vlag *"Registreer ook deelnemers"* (`registreer_deelnemers`).

---

## 📋 Features & Functionaliteiten

### 1. Bezoekenregistratie & Balieformulier ('Nieuw bezoek')
*   **Geoptimaliseerd Balieformulier:** De optie 'Nieuw bezoek' is speciaal ontworpen voor touchscreens, tablets en drukke inloopmomenten.
*   **Sticky Sessie-Context:** Datum, actieve Digidokter en consultatielocatie blijven gedurende de hele sessie automatisch bewaard en vooraf geselecteerd.
*   **Touch Segmented Buttons:** Grote, vlot tikbare knoppen voor 'Nieuwe bezoeker (Ja/Nee)', geslacht, leeftijdscategorie en toesteltype.
*   **Snelle Onderwerp-Tags:** Met één tik populaire thema's (itsme, WhatsApp, E-mail, Smartschool, Wifi/Router) toevoegen aan de hulpvraag.
*   **Resultaat van het bezoek (Afloop):** Onder 'Hulpvraag/onderwerp' kan de digidokter het resultaat van de consultatie selecteren (bijv. *Vraag beantwoord*, *Bezoeker komt later terug*, *Bezoeker doorverwezen*, *Vraag onmogelijk te beantwoorden*, *Andere*). Dit veld is conditioneel en verschijnt uitsluitend indien de organisatie minstens één resultaat heeft ingesteld in de stamgegevens.
*   **Opslaan & Volgende bezoeker:** Eén opvallende actieknop slaat de consultatie op en zet het scherm direct klaar voor de volgende bezoeker.
*   **Detailpagina & AI-Inzage:** Op de detailpagina van een registratie worden alle gegevens overzichtelijk getoond, inclusief het geregistreerde resultaat en de AI-vraagclassificatie (toegewezen categorie, zekerheidsscore in % en de toelichting/motivatie van het model).
*   **Filterbehoud bij Navigatie:** Bij het doorklikken naar de detailpagina (oogje) of het wijzigingsformulier (potloodje) en het vervolgens terugkeren naar het registratieoverzicht blijven alle actieve filters en zoekopdrachten bewaard.
*   **Dynamische Genderidentiteit:** Het geslacht van de bezoeker wordt gekozen uit de geconfigureerde genderidentiteiten van de organisatie (standaard 'Man' en 'Vrouw', uitbreidbaar via stamgegevens).
*   **Optionele Postcode-registratie per Organisatie:** Organisaties kunnen via Platformbeheer (`registreer_postcode`) een optioneel postcodeveld activeren op registratieformulieren. In het snelle balieformulier verschijnen de top-5 meest gebruikte postcodes automatisch als klikbare snelkeuze-chips, en op het statistiekendashboard (Tab 1) wordt automatisch de kaart *Spreiding per Postcode* getoond. Organisaties die dit niet activeren merken niets van deze extra optie.
*   **Consultatielocaties:** Indien er binnen de organisatie meerdere locaties zijn gemarkeerd als *"Gebruikt voor consultaties"*, kan de specifieke locatie direct worden geselecteerd. Bij exact één consultatielocatie wordt deze automatisch zonder extra dropdown toegekend.
*   **Realtime Asynchrone AI-classificatie:** Zodra een consultatie wordt opgeslagen of bewerkt, wordt de vraag op de achtergrond binnen 1-2 seconden geanalyseerd via Google Gemini AI en toegekend aan de passende categorie.
*   **Optionele 'Alleen eigen registraties tonen' restrictie:** Wanneer geconfigureerd via groepenbeheer, wordt de Digidokter-filterdropdown verborgen en toont het registratieoverzicht uitsluitend de consultaties van de ingelogde digidokter.
*   Vrijwilligers (digidokters) met schrijfrechten op registraties hebben ook de mogelijkheid om registraties te wissen bij invoerfouten.

### 2. Agenda & Planning
*   Ondersteunt eenmalige en terugkerende activiteiten (dagelijks, wekelijks, maandelijks) met een optionele einddatum.
*   **Filterbehoud bij Navigatie:** Ingestelde filters (zoals datumperiode, type, locatie, digidokter) blijven behouden wanneer men doorklikt naar het wijzigings-, detail- of annuleringsformulier en terugkeert naar de lijst (`terug_url`).
*   **Gelijktijdige Bewerkingsvergrendeling (Pessimistic Locking):** Voorkomt dat twee beheerders gelijktijdig hetzelfde agenda-item bewerken (`AgendaItemLock`) met automatische timeout en verlenging.
*   Uur- en datumfilters (toekomstige vs. voorbije activiteiten tonen).
*   Sorteerbare kolommen op alle eigenschappen (datum, tijd, locatie, type, etc.).
*   Aanpasbare status (actief/gedeactiveerd) en badgekleur per activiteitstype (Blauw, Teal, Paars, Oranje) die direct in de agenda-lijst worden getoond.
*   **Deelnemersregistratie & Capaciteitsbeheer:** Activiteitstypes kunnen gemarkeerd worden met de vlag *"Registreer ook deelnemers"* (`registreer_deelnemers`). Bij agenda-items van dit type kunnen deelnemers worden toegevoegd, gewijzigd of gewist via een realtime gefilterde keuzelijst (List of Values) en een naadloze snelle pop-up modal (inclusief toevoegen via Enter). Per deelnemer worden naam, postcode, leeftijdscategorie (LOV) en toestel (LOV) geregistreerd. Tevens kan een optioneel maximaal aantal deelnemers (`max_deelnemers`) ingesteld worden. Het systeem bewaakt dat de capaciteit niet overschreden wordt en dat het maximum achteraf niet lager ingesteld kan worden dan het aantal reeds ingeschreven deelnemers. In de agendalijst wordt de bezetting (`X / Y deelnemers`) en een `(volzet)` indicatie getoond. Onder Beheer (`/beheer/deelnemers`) is een volledige CRUD voor deelnemers voorzien met zoekfunctie op naam en postcode.

### 3. Statistieken & Dashboard
Gepresenteerd via vier duidelijke tabbladen op de `/statistieken` pagina:
*   **Bezoekers & Consultaties:** Tijdlijn per week (jaar-op-jaar), maandelijkse verdelingen, verdeling over locaties, nieuwe vs. terugkerende bezoekers, meest populaire leeftijdscategorieën, toestellen, geslachtsverdeling, overzicht van **Resultaten van het bezoek** (met procentuele verdeling over alle consultaties met een geregistreerd resultaat) en drukste dagen.
*   **Vrijwilligers & Agenda:** Totaal aantal gepresteerde uren per digidokter, sessies per locatie en activiteitstype, urentrend per maand en de **Druktest ratio** (gemiddeld aantal bezoeken per aanwezige vrijwilliger per sessie, uitsluitend berekend voor activiteiten in het verleden).
*   **Vragen & AI-Analyse:** AI-gestuurde analyse van consultaties met realtime KPI's (dekkingsgraad, populairste categorie, gemiddelde zekerheid), categorie-staafdiagram, top-5 maandelijkse evolutiegrafiek en kruistabellen per apparaat en leeftijdscategorie.
*   **Activiteiten & Deelnemers:** Diepgaande statistieken over groepsactiviteiten en workshops met deelnemersregistratie. Toont unieke deelnemers, totale inschrijvingen, gemiddelde bezetting per sessie, bezettingsgraad en volzet-percentage, een gecombineerde tijdlijngrafiek (deelnemers en sessies), deelnemersretentie/frequentie (eenmalig vs. vaste kern), demografie (leeftijdscategorieën, meegebrachte toestellen en postcode-spreiding), overzichten per activiteitstype en locatie, en een overzichtstabel van recente activiteiten met capaciteitsbadges.
*   **Filter 'Alle jaren' & Tab-behoud:** Ondersteunt filteren per specifiek jaar én over 'Alle jaren' heen, waarbij het geopende tabblad altijd actief blijft bij filterwijzigingen.

### 4. Documentbeheer
*   Volledige hiërarchische mappenstructuur per organisatie.
*   Uploaden en downloaden van bestanden (PDF, Word, OpenDocument, Excel, Markdown, afbeeldingen, tekst) met een limiet van 16 MB per bestand.
*   Binaire bestandsobjecten worden direct in de database opgeslagen (`LargeBinary`), zodat ze automatisch meegaan in databasebackups en isolatie.
*   **Rijke In-Browser Document Viewer:** Volledige browser-weergave voor een breed scala aan formaten:
    *   *Microsoft Word (`.docx`, `.docm`) & OpenDocument Tekst (`.odt`):* Gestructureerde A4-papierweergave van koppen, alinea's, opmaak (vet/cursief/onderlijnd/doorstreept), lijsten en tabellen.
    *   *Microsoft Excel & Spreadsheets (`.xlsx`, `.xlsm`, `.csv`, `.tsv`):* Multi-sheet tabbladen, kolomkoppen, rijnummering en interactieve zoekbalk om realtime binnen het werkblad te filteren.
    *   *Markdown (`.md`, `.markdown`):* Renderen van Markdown naar GitHub-stijl HTML met tabellen en codeblokken.
    *   *Platte tekst & Code (`.txt`, `.json`, `.xml`, `.log`, `.yaml`, `.sql`, etc.):* Donker thema met regelnummers en JSON formattering.
    *   *PDF & Afbeeldingen (`.pdf`, `.png`, `.jpg`, `.webp`, `.svg`):* Directe inline weergave beveiligd met strikte CSP-sandboxing.
    *   *Viewer Werkbalk:* Snelle knoppen voor **Afdrukken**, **Tekst kopiëren** naar het klembord en **Origineel downloaden**.
*   **Versiebeheer:** Mogelijkheid om bestaande documenten te overschrijven, waarbij het versienummer automatisch wordt verhoogd (v1, v2, v3...).
*   **Full-text zoeken (inclusief documentinhoud):** De zoekbalk doorzoekt niet alleen mappen, bestandsnamen en omschrijvingen, maar ook de volledige tekstinhoud van documenten (Word `.docx`, OpenDocument `.odt`, PDF `.pdf`, Excel `.xlsx` en tekstbestanden). Bij een inhoudsmatch toont de resultatentabel een badge *Gevonden in inhoud* met een contextfragment (snippet) rondom de zoekterm.
*   Toegang is afgeschermd voor gebruikers met de rol `lezer`.

### 5. Evaluatieformulieren voor Activiteiten & Digicafés
*   **Activiteitstype-integratie:** Activiteitstypes kunnen worden gemarkeerd met de vlag `"Evaluatieformulier gewenst"` (`heeft_evaluatie`), standaard actief voor **Digicafé**.
*   **Dynamische Vragenlijst-editor:** Beheerders kunnen per activiteitstype dynamisch een onbeperkt aantal vragen toevoegen, bewerken, van volgorde wisselen of verwijderen.
*   **Ondersteunde Vraagtypes:** Multiple choice (met configureerbare opties horizontaal gerangschikt) en vrije open tekstvelden, met optionele verplichting.
*   **Geautomatiseerde E-mailuitnodigingen & Herinneringen:** Na afloop van een sessie worden gekoppelde digidokters automatisch uitgenodigd via een unieke, beveiligde token-URL (`/evaluaties/invullen/<token>`). Beheerders kunnen uitnodigingen ook handmatig verzenden en gerichte herinneringsmails sturen naar digidokters die het formulier nog niet hebben ingevuld, inclusief visuele statusindicatoren per digidokter.
*   **In-App Formulier Invullen & Notificaties:** Vrijwilligers en medewerkers kunnen hun evaluaties niet alleen via de e-maillink, maar ook direct later via de webapplicatie invullen (`/evaluaties/agenda/<id>/invullen`):
    *   *Agenda Attentiebanners & Actieknoppen:* In de agenda verschijnt een waarschuwingsbanner met het aantal openstaande evaluaties en een knop "Evaluatie invullen" bij voltooide activiteiten waar de vrijwilliger aanwezig was.
    *   *Menu-notificatiebadge:* Naast het menu-item "Evaluaties" toont een opvallende badge het aantal nog in te vullen formulieren voor de ingelogde gebruiker.
    *   *Snelfilter & Statusoverzicht:* Op het evaluatie-overzicht kunnen medewerkers met één klik filteren op "Enkel mijn openstaande evaluaties", met duidelijke statusindicatoren (*Ingevuld*, *Nog invullen*, *Overgeslagen*, *Niet aanwezig*).
*   **Evaluatie Overslaan (`is_overgeslagen`):** Vrijwilligers en deelnemers kunnen er via de applicatie of de uitnodigingslink expliciet voor kiezen om een evaluatie voor een sessie over te slaan ("Deze evaluatie overslaan"). De openstaande status en notificatiebanners verdwijnen dan direct en er worden geen herinneringsmails meer verstuurd.
*   **Wijzigen na Inzending (Auteurs, Beheerders & Platformbeheerders):** Ingevulde evaluatieformulieren kunnen na verzending flexibel worden aangepast:
    *   *Auteurs:* Kunnen hun ingediende reactie heropenen en bijwerken via de in-app bewerkknop of via de unieke e-mail tokenlink (*"Antwoorden wijzigen"*).
    *   *Beheerders & Platformbeheerders:* Kunnen evaluatiereacties van alle sessies binnen hun organisatie (of platformbreed) inzien en corrigeren via de sessiedetailpagina (`/evaluaties/reactie/<id>/bewerken`).
    *   *Onbevoegden:* Reguliere medewerkers die niet de auteur zijn en lezers kunnen andermans ingevulde evaluaties niet wijzigen.
*   **Registratie:** Inzendingen registreren de specifieke digidokter, het gebruikersaccount (`user_id`), de timestamp (`ingediend_op`) en de antwoorden als JSON data, met bescherming tegen dubbele records.
*   **Resultatenoverzicht & Filter:** Inzage in alle reacties per activiteit met filters op activiteitstype, reacties en persoonlijke openstaande formulieren, inclusief detailinzage per sessie.

### 6. Wachtwoordbeheer, Eerste Inlog & Herstelprocedure
*   **Eerste Inlog & Verplichte Wachtwoordwissel:** Wanneer een beheerder een nieuw gebruikersaccount aanmaakt met een tijdelijk wachtwoord, wordt de gebruiker bij de allereerste login direct doorgestuurd naar het formulier om een persoonlijk wachtwoord in te stellen (`/wachtwoord_wijzigen`). De organisatiecontext (`organisatie_id`) wordt hierbij naadloos bewaard zodat de gebruiker direct aan de slag kan.
*   **Wachtwoord Vergeten & Zelfherstel:** Ingebouwde herstelprocedure via het inlogscherm (`/wachtwoord-vergeten`).
*   **Beveiligde Verificatiecode:** Gebruikers voeren hun e-mailadres in en ontvangen een 6-cijferige verificatiecode op hun e-mailadres via de Brevo HTTPS REST API met een geldigheidsduur van exact 30 minuten.
*   **Validatie:** Bij het instellen van een nieuw wachtwoord wordt direct gecontroleerd op wachtwoordcomplexiteit en veiligheidseisen.

### 7. Database Auditing & GUI
*   Volledige auditing van alle CRUD-acties (Create, Update, Delete) via SQLAlchemy-sessielisteners.
*   Opslag van gewijzigde gegevens (oude vs. nieuwe waarden) in JSON-formaat.
*   GUI-pagina (`/beheer/audit-log`) exclusief toegankelijk voor beheerders en platformbeheerders.
*   **Sorteerbare Kolommen:** Alle tabelkolommen (Tijdstip, Gebruiker, Operatie, Tabel, Record ID en voor platformbeheerders Organisatie) zijn volledig interactief sorteerbaar met duidelijke pijltjes (oplopend en aflopend). De sorteervolgorde blijft behouden bij paginering en bij het toepassen van filters.
*   **Alfabetische Dropdown-filters voor Gebruiker en Tabel:** De filters voor Gebruiker en Tabel zijn dropdownlijsten (in plaats van vrije tekstinvoer) waarin alle unieke gebruikers en tabellen uit de auditdata alfabetisch gerangschikt zijn.
*   Interactieve details-modal met duidelijke vergelijkingstabel (groen/rood) van wijzigingen.
*   Filters op datum (van-tot), gebruiker, operatie, tabel, organisatie (voor platformbeheerders) en de switch "Toon ook logins" (inlogacties worden standaard verborgen om de loglijst overzichtelijk te houden).
*   Subtiele weergave van record-IDs in alle data-weergaven ter vereenvoudiging van auditing.

### 8. Stamgegevensbeheer & Veilig Wissen
*   **Volledig beheer van keuzelijsten:** Beheerders en platformbeheerders kunnen binnen hun organisatie locaties, activiteitstypes, leeftijdscategorieën, toestellen, herkomstbronnen, **genderidentiteiten**, **functies** en **resultaten (afloop van het bezoek)** aanmaken, bewerken, activeren/deactiveren en handmatig van volgorde veranderen.
*   **Statusfilters op alle pagina's:** Elke stamgegevens-beheerpagina bevat een handige statusfilter (*Alle items*, *Enkel actieve items*, *Enkel gedeactiveerde items*) om direct een overzichtelijk beeld te krijgen.
*   **Locaties voor Consultaties:** Locaties kunnen worden aangeduid met de optie *"Gebruikt voor consultaties"*. Enkel locaties met deze vlag verschijnen bij de registratie van consultaties en in het consultatielocatiefilter.
*   **Conditionele registratie-integratie van Resultaten:** Indien een organisatie geen resultaten wenst te registreren, kunnen alle items in Resultaten worden gewist of leeg gelaten; het veld verdwijnt dan automatisch uit de consultatieformulieren en de exportfilter.
*   **Mapping van gedeactiveerde entries:** Gedeactiveerde leeftijdscategorieën en toesteltypes kunnen in het beheer worden gekoppeld (gemapt) naar een actieve categorie. Historische consultaties blijven intact in de database, maar worden in overzichten, filters, detailweergaven, statistieken en exports automatisch getoond en geaggregeerd onder de gemapte actieve categorie.
*   **Geavanceerde filters in het consultatieoverzicht:** De overzichtspagina van registraties bevat kolommen en filters op zoekterm, digidokter, locatie, toesteltype, geslacht, leeftijdscategorie, resultaat en datum (van-tot). De dropdowns tonen enkel actieve opties; filteren op een optie matcht automatisch ook historische registraties met een gekoppelde inactieve entry.
*   **Referentiecontroles bij wissen:** Stamgegevens kunnen uitsluitend permanent gewist worden als er **geen enkele andere data naar verwijst**:
    *   *Locaties:* Mag niet gewist worden zolang er nog gekoppelde agenda-activiteiten of geregistreerde consultaties zijn.
    *   *Activiteitstypes:* Mag niet gewist worden zolang er gekoppelde agenda-activiteiten of ingevulde evaluaties zijn.
    *   *Leeftijdscategorieën & Toestellen:* Mogen niet gewist worden zolang er nog geregistreerde consultaties óf gekoppelde deelnemers aan verbonden zijn.
    *   *Herkomst, Genderidentiteiten & Resultaten:* Mogen niet gewist worden zolang er nog geregistreerde consultaties aan gekoppeld zijn.
    *   *Functies:* Mogen niet gewist worden zolang ze nog toegekend zijn aan één of meerdere gebruikers.
*   **Duidelijke gebruikersfeedback:** Indien een item nog in gebruik is, wordt de verwijderknop automatisch gedeactiveerd met een tooltip die het aantal gekoppelde records vermeldt. Indien ongebruikt, kan het item met één klik en bevestiging definitief worden verwijderd.

### 9. CSV Import-script (`scripts/import_agenda.py`)
Een robuust CLI-script om historische CSV-bestanden met agenda-items en aanwezigheden te importeren:
*   **Naam-opschoning:** Filtert achternamen en toevoegingen (zoals `(bib)` of `(eenmalig)`) weg, zodat enkel de voornaam wordt gebruikt.
*   **LukS-regel:** Vervangt alle namen die beginnen met `LukS` (case-insensitive) automatisch door `Luk`.
*   **Case-insensitive matching:** Voorkomt duplicaten in de database door hoofdletterongevoelig te zoeken naar bestaande digidokters (bijv. `daniël` wordt gekoppeld aan de bestaande `Daniël`).
*   **Duplicatenpreventie:** Slaat rijen met identieke combinaties van `(datum, uur_van, uur_tot, type_id)` automatisch over.

### 10. Keep-alive & Health Check (`/ping`)
*   **Health Check Endpoint:** Het endpoint `/ping` geeft simpelweg de tekst `'OK'` terug en dient om te verifiëren of de applicatie actief is.
*   **Bypass:** Dit endpoint omzeilt alle authenticatie-, autorisatie- en multi-tenancy-controles, waardoor externe monitoringtools of keep-alive scripts de app snel en zonder database-overhead kunnen controleren.
*   **Keep-alive Workflow:** Een GitHub Actions-workflow (`.github/workflows/keep-alive.yml`) roept dit endpoint elke 10 minuten aan (tussen 8u en 22u Brusselse tijd) om te voorkomen dat de gratis Render.com-instantie in slaap valt.

### 11. Platformbeheer & Organisatiebeheer
*   **Globaal Platformdashboard (`/platform/dashboard`):**
    *   *Geaggregeerde Platform-KPI's:* Direct inzicht in het totaal aantal consultaties over alle aangesloten gemeenten heen, het totaal aantal actieve vrijwilligers (inclusief unieke personen), aangesloten gemeenten en sessies.
    *   *Interactieve Visualisaties:* Chart.js staafgrafiek voor de consultatiespreiding per gemeente en doughnutgrafiek voor de verdeling van actieve vrijwilligers.
    *   *Spreidingstabel:* Volledige tabel met statusbadges, aantal consultaties, percentage-aandeel in het netwerk (met dynamische voortgangsbalken), actieve vrijwilligers, sessies en actieve koppelingen per gemeente.
    *   *Periodefilter:* Selecteerbaar kalenderjaar of totaaloverzicht ("Alle jaren").
*   **Systeemmonitor Dashboard (`/platform/systeemmonitor`):**
    *   Een geavanceerd controle- en telemetriedashboard exclusief voor platformbeheerders, opgedeeld in vier gerichte realtime tabbladen:
        *   *Gezondheid (Health):* Realtime status- en responstijdcontroles van kerndiensten (database, Brevo mail/SMTP-connectiviteit, sessies, schijfruimte en achtergrondtaken) met duidelijke statusbadges (Gezond, Let op, Fout).
        *   *Gebruik & Sessies:* Live inzicht in gelijktijdig actieve ingelogde gebruikers (afgelopen 15 en 30 minuten op basis van `users.laatste_activiteit`), actieve sessies per aangesloten gemeente en een gedetailleerde gebruikerslijst met actuele tijdstippen.
        *   *Telemetrie & Pagina-activiteit:* Statistieken over pageviews per pagina/endpoint (vandaag en over de afgelopen 30 dagen), gebruiksintensiteit per organisatie en een interactieve activiteitstrendgrafiek met duidelijke verticale as-titel ("Aantal paginabezoeken").
        *   *Systeemfoutenlogboek:* Centraal overzicht van geregistreerde applicatiefouten (HTTP 500 serverfouten, mislukte inlogpogingen, 429 rate limits), inclusief technische details, endpoint, IP-adres en stacktrace, met de mogelijkheid om fouten te markeren als "Opgelost" of te "Heropenen".
*   **Aanpasbare E-mailsjablonen (`/platform/emailsjablonen`):**
    *   Platformbeheerders kunnen de standaardteksten en onderwerpen van uitnodigings- (`evaluatie_uitnodiging`) en herinneringsmails (`evaluatie_herinnering`) direct via de beheerinterface aanpassen.
    *   *Dynamische Placeholders:* Ondersteuning voor variabelen zoals `{naam}`, `{activiteit}`, `{datum}`, `{uur_van}`, `{uur_tot}`, `{locatie}`, `{omschrijving_blok}` en `{link}` met handige klikbare invoegbadges.
    *   *Real-time Live Preview:* Een split-screen weergave die direct toont hoe de e-mail eruitziet met realistische dummy-data.
    *   *Fabrieksherstel:* Met één klik kan elk sjabloon worden hersteld naar de standaardinstellingen.
*   **Multi-tenant Organisatiebeheer & Behoud van Menukeuze:**
    *   Platformbeheerders kunnen nieuwe organisaties toevoegen, bewerken, en gebruikers koppelen aan organisaties met specifieke rollen.
    *   *Behoud van Menukeuze:* Wanneer een platformbeheerder of gebruiker met meerdere organisaties wisselt van actieve organisatie via de selector, behoudt de applicatie automatisch de huidige pagina en menukeuze (mits toegestaan binnen de geselecteerde organisatie), in plaats van altijd terug te keren naar het registratieoverzicht.
*   **Centrale Sjabloon-organisatie (`Sjabloon`):** Een speciale beschermde tenant met slug `sjabloon` dient als referentie-blauwdruk voor het hele platform.
    *   Wanneer een platformbeheerder een nieuwe gemeente of organisatie aanmaakt, worden alle actieve stamgegevens (leeftijdscategorieën, toestellen, activiteitstypes, evaluatieformulieren & vragen, locaties, herkomsten, genderidentiteiten en functies) automatisch gekopieerd uit deze Sjabloon-organisatie.
    *   Aanpassingen die de beheerder in de stamgegevens van de Sjabloon-organisatie maakt, gelden direct als de nieuwe standaard voor alle toekomstige organisaties.
    *   **Strikte Beperking:** In de organisatie "Sjabloon" kunnen uitsluitend stamgegevens worden beheerd. Transacties zoals registraties, agenda-items, feedback, documenten en evaluaties zijn geblokkeerd om vervuiling van het standaardsjabloon te voorkomen.
*   **Demonstratie-omgeving (`Demo`):** Een speciale tenant met slug `demo` en vlag `is_demo=True`, bedoeld om kandidaat-gemeenten en geïnteresseerden het platform volledig te laten uitproberen.
    *   *Standaard Stamgegevens:* Krijgt bij initialisatie en reset automatisch een volledige kopie van alle actieve stamgegevens uit de Sjabloon-organisatie.
    *   *Standaard Demo Gebruikers:* Bevat drie voorgeconfigureerde gebruikersaccounts met wachtwoord `digidokters` (zonder verplichte wachtwoordwissel bij eerste aanmelding):
        *   `lezer@example.com` (gekoppeld aan groep *Lezers*)
        *   `medewerker@example.com` (gekoppeld aan groep *Medewerkers*)
        *   `beheerder@example.com` (gekoppeld aan groep *Beheerders*)
    *   *Realistische Seed Data:* Voorzien van consultaties, voorbije en toekomstige agenda-sessies, workshops met geregistreerde deelnemers, evaluatieformulieren en -reacties, documenten en feedbackvoorstellen.
    *   *1-Klik Reset / Refresh:* Platformbeheerders kunnen de Demo-omgeving op elk moment met één simpele klik herstellen naar de standaard demodata (via de banner in de interface, via het platformdashboard of via het CLI-commando `flask reset-demo`).
    *   *Duidelijke Banner:* Zowel voor gewone gebruikers als beheerders toont een opvallende infobanner dat het om een demo-omgeving gaat die op elk moment kan worden gereset.
*   **Organisaties Wissen met Cascading Cleanup:** Mogelijkheid om overbodige organisaties permanent te wissen (`/platform/organisaties/<id>/verwijderen`).
    *   **Veiligheid:** De hoofdorganisatie (ID 1), de template-organisatie (`Sjabloon`) en de demonstratie-organisatie (`Demo`) zijn permanent beschermd tegen wissen.
    *   **Volledige Cleanup:** Alle bijbehorende data (registraties, agenda-items, evaluaties, documenten, mappen, stamgegevens en gebruikerskoppelingen) wordt automatisch en geordend verwijderd.
    *   **Duidelijke Waarschuwing:** De interface toont een rode modal die expliciet waarschuwt voor de onomkeerbaarheid en de lijst van alle data die permanent verloren gaat.

### 12. Feedback & Meedenken (Foutjes & Voorstellen)
*   **Nieuwe Rubriek 'Algemeen':** In het linkermenu is een speciale rubriek `Algemeen` toegevoegd waarin zowel **Feedback** (`/feedback/`) als **Privacy & AVG** gecentraliseerd zijn.
*   **Twee Categorieën:** Gebruikers kunnen kiezen tussen **"Voorstel"** (ideeën en verbeteringen) en **"Foutje?"** (bugmelding of afwijkend gedrag).
*   **Automatische Gegevens:** De naam van de indiener en de exacte timestamp worden automatisch geregistreerd en zijn strikt niet-wijzigbaar om betrouwbaarheid te borgen.
*   **Screenshots Uploaden:** Ondersteuning voor het uploaden van schermafbeeldingen (PNG, JPG, JPEG, GIF, WEBP tot 5 MB), veilig opgeslagen als binaire data in de database (`LargeBinary`) en voorzien van een ingebouwde preview- en zoomfunctie in de detailweergave.
*   **Interactief Stemmen:** Gebruikers kunnen hun stem uitbrengen met een duim omhoog (👍) of duim omlaag (👎). Het aantal stemmen staat compact naast het betreffende icoon vermeld. Nogmaals op dezelfde duim klikken trekt de stem in; klikken op de tegenovergestelde duim past de stem aan.
*   **Conversatiedraad per Item:** Onder elk item kunnen gebruikers inhoudelijk reageren. Bij elke bijdrage worden automatisch auteur en tijdstip vastgelegd.
*   **Rolgebaseerde Rechten:**
    *   *Medewerkers & Beheerders:* Kunnen feedback indienen, stemmen en deelnemen aan de conversatie.
    *   *Lezers:* Hebben enkel leesrechten (kunnen de items en reacties raadplegen, maar kunnen niets toevoegen, stemmen of reageren).
*   **Afsluiten door Beheerders:** Beheerders kunnen een item met één klik **afsluiten** (waarna er niet meer op gestemd of gereageerd kan worden) of heropenen.
*   **Overzichtslijst:** Standaard chronologisch gesorteerd (nieuwste items bovenaan). Afgesloten items worden herkenbaar grijs getoond (*greyed out*). Snelfilters voor Alle / Open / Afgesloten, type-selectie en realtime zoekfilter.
*   **Automatisch bijhouden van weergaven (`FeedbackView`):** Het platform registreert per gebruiker het exacte tijdstip waarop de overzichtslijst (`/feedback/`) of een specifieke detailpagina (`/feedback/<id>`) voor het laatst is bekeken.
*   **Klikbare Notificatie-banners bovenaan elke pagina:**
    *   *Nieuwe reactie op eigen feedback:* Zodra een collega reageert op een door de gebruiker ingediend item, verschijnt direct bovenaan elke pagina een klikbare melding (`💬 Nieuwe reactie op uw feedback...`) met directe link naar het gesprek.
    *   *Nieuwe feedback door een collega:* Zodra een collega binnen de organisatie (of platform-breed voor platformbeheerders) een nieuw voorstel of foutje indient dat de gebruiker nog niet heeft gezien, verschijnt er een klikbare melding met een knop om het direct te bekijken.
    *   *Permanente weergave & Wegklikken:* De notificatie verdwijnt niet automatisch na enkele seconden, maar blijft permanent zichtbaar tot het betreffende item wordt geopend, of totdat de gebruiker op het sluitkruisje (`×`) klikt om de melding als gelezen te markeren.

### 13. AI-Vraaganalyse & Monitoring (Gemini AI)
*   **Automatische Real-time Classificatie:** Consultatievragen worden bij het opslaan op de achtergrond (asynchroon via daemon threads) geanalyseerd door Google Gemini AI (`gemini-2.5-flash`) en ingedeeld in 10 gestandaardiseerde hoofdcategorieën.
*   **Betrouwbaarheid & Motivatie:** Ieder resultaat bevat een zekerheidsscore (0–100%) en een motivatie/toelichting van het model.
*   **Beheer van Vraagcategorieën (`/platform/vraagcategorieen`):** Centrale lijst van categorieën met AI-richtlijnen en definities. Alleen toegankelijk voor platformbeheerders.
*   **Monitoring & Interactieve Detail-Popups (`/platform/vraagclassificaties`):** Overzichtstabel met filters op onzekere AI-scores (< 80%), organisatie en categorie. Alle rijen zijn klikbaar en openen direct een popup-modal met de volledige registratiedetails. Platformbeheerders kunnen classificaties handmatig overriden of met één klik opnieuw laten analyseren door de AI.
*   **Asynchrone Batch-analyse:** De knop "Batch-analyse starten" draait volledig asynchroon in de achtergrond met realtime statusindicatie (`/api/vraagclassificaties/batch-status`), waardoor de app direct bruikbaar blijft zonder time-outs of vastlopende webpagina's.
*   **Batch- & CLI-seeding:** Ondersteunt batchverwerking van historische consultaties via `flask seed-vragenanalyse` of de batchknop in de webinterface.

### 14. App Documentatie (Centraal & Gemeenschappelijk)
*   **Platformbrede Kennisbank (`/app-documentatie`):** Bevindt zich in de rubriek `Algemeen` tussen *Feedback* en *Privacy & AVG*.
*   **Gedeeld over alle Organisaties:** Documenten (zoals gebruikershandleidingen, security-audits en technische documentatie) worden één keer geplaatst en zijn direct beschikbaar voor alle aangesloten gemeenten.
*   **Mappen, Viewer & Full-text Zoeken:** Hiërarchische mappen, documentupload tot 16 MB, rijke in-browser viewer (Word, ODT, Excel, Markdown, PDF, afbeeldingen, tekst), versiebeheer bij overschrijven (`v1`, `v2`...) en full-text doorzoeking van documentinhoud.
*   **Rechten:** Alle gebruikers (lezers, medewerkers, beheerders) kunnen documenten inzien en downloaden; beheeracties (uploaden, mappen, bewerken, wissen) zijn gereserveerd voor platformbeheerders.

### 15. Inklapbare Navigatie & Interface-ergonomie
*   **Inklapbare Rubrieken:** Alle rubrieken in de linker zijbalk zijn inklapbaar met geanimeerde indicators. De actieve inklapstatus wordt automatisch per gebruiker/browser bewaard in `localStorage`.
*   **Consequente 'Bezoeker'-terminologie:** Overal in formulieren, exports en statistieken is overgeschakeld op de gastvrije en AVG-conforme term "Bezoeker" (i.p.v. "Klant" of "Cliënt").
*   **Digidokter-voorselectie:** Bij een nieuw bezoek wordt de ingelogde gebruiker automatisch als actieve Digidokter ingesteld om herhaald klikwerk te vermijden.

### 16. Vrijwilligersfuncties & Zelfbediening Gebruikersprofiel
*   **Functies Stamgegevens (`/beheer/functies`):** Beheer van vrijwilligersfuncties per organisatie (standaard 'Digidokter', 'Digihelper' en 'Lesgever'). Functies kunnen worden toegevoegd, gewijzigd, geactiveerd/gedeactiveerd en gerangschikt.
*   **Toekennen aan Gebruikers:** Beheerders kunnen in het gebruikersbeheer (`/beheer/gebruikers`) één of meerdere functies toekennen aan een medewerker of beheerder, en een contacttelefoonnummer registreren.
*   **Zelfbediening via Linkeronderhoek (`/wachtwoord`):** Gebruikers kunnen door op hun naam linksonder te klikken zelf:
    *   Hun e-mailadres en contacttelefoonnummer aanpassen.
    *   De functies die ze binnen de huidige organisatie opnemen direct selecteren of aanpassen via handige selectievakjes.
    *   Optioneel hun wachtwoord wijzigen.

### 17. Groepen & Autorisatiebeheer (Dynamisch Multi-Tenant RBAC)
*   **Configureerbare Groepen per Organisatie (`/beheer/groepen`):** Beheerders kunnen binnen hun organisatie flexibel autorisatiegroepen aanmaken, bewerken, activeren of deactiveren om aan te sluiten bij de lokale werking van hun bib of bestuur.
*   **Fijnmazige Permissiematrix:** Per groep kan voor elke functionele module (`Registraties`, `Agenda`, `Evaluaties`, `Documenten`, `Statistieken`, `Export`, `Feedback`, `Stamgegevens`, `Gebruikersbeheer`, `Groepenbeheer`, `Backups`, `Auditlogs`, `App documentatie`) het toegangsniveau worden ingesteld:
    *   `Geen toegang` (`geen`): De module is verborgen in de navigatie en afgeschermd in de backend.
    *   `Alleen lezen` (`lezen`): Gebruiker kan gegevens raadplegen en filteren, maar niets toevoegen, wijzigen of wissen.
    *   `Lezen en schrijven` (`schrijven`): Volledige operationele rechten binnen de module.
*   **Preset Knoppen:** Handige snelknoppen in het formulier ("Alles Geen", "Alles Lezen", "Alles Schrijven") om de matrix in één klik volgens gewenste standaarden in te stellen.
*   **Meervoudig Groepslidmaatschap & "Hoogste Recht Wint":** Gebruikers kunnen in gebruikersbeheer (`/beheer/gebruikers`) worden gekoppeld aan meerdere groepen tegelijk. Het permissiesysteem past per module altijd de meest permissieve regel toe (`schrijven` > `lezen` > `geen`).
*   **Automatische Rol-afleiding:** In het gebruikersbeheerformulier wijst de beheerder uitsluitend groepen toe; de onderliggende rol (`lezer`, `medewerker`, `beheerder`) wordt automatisch veilig afgeleid uit de geselecteerde groepen.
*   **Weergave van Effectieve Groepsnaam:** In plaats van een statische rol toont het platform (in het organisatieselectiescherm `/select-organisatie`, de zijbalk en de profiel-footer) altijd de actuele toegekende groepsnaam van de gebruiker.
*   **Speciale Restrictie: Alleen Eigen Registraties Tonen:** In te schakelen per groep. Wanneer actief, wordt de Digidokter-filterdropdown verborgen en toont het consultatieoverzicht uitsluitend registraties gekoppeld aan het eigen Digidokter-profiel.
*   **Beschermde Standaardgroepen & Waarborging Platformbeheerders:** De vier basisgroepen (`Lezers`, `Medewerkers`, `Beheerders`, `Platformbeheerders`) zijn beschermd tegen hernoemen of verwijderen. De groep **Platformbeheerders** kan bovendien niet worden gedeactiveerd of ingeperkt qua permissies om te allen tijde beheercontinuïteit te garanderen.

### 18. Platformbeheer & Multi-Organisatie Koppelingen (`/platform/koppelingen`)
*   **Centraal Koppelingenoverzicht:** Platformbeheerders kunnen alle toewijzingen van gebruikers aan organisaties overzien en beheren.
*   **Flexibele Filters:** Filteren op organisatie, groep en actieve status.
*   **Wildcard Zoekfilter op Gebruikers:** Filteren op naam of e-mail met wildcard-ondersteuning (bijv. `*beheerder*`, `admin?`).
*   **Directe Navigatie:** Het e-mailadres van de gebruiker is een klikbare link die direct de bewerkfiche van de desbetreffende gebruiker opent.
*   **Groepenselectie via Checkboxen:** Bij het toevoegen van een nieuwe koppeling kunnen gewenste groepen (`Medewerkers`, `Beheerders`, `Lezers`) direct worden aangevinkt.

### 19. Interne & Platform Communicatie (Broadcast E-mails & Historiek)
*   **Lokale Organisatiecommunicatie (`/beheer/communicatie`):**
    *   *Doelgroepselectie:* Beheerders kunnen gerichte mededelingen sturen naar *Alle actieve gebruikers*, *Enkel beheerders* of *Enkel medewerkers & digidokters*.
    *   *Dynamische Validatie per Doelgroep:* De interface toont automatisch realtime welke accounts binnen de geselecteerde doelgroep geen e-mailadres hebben geconfigureerd. Indien alle geselecteerde gebruikers een e-mailadres hebben, wordt de waarschuwing automatisch verborgen.
    *   *Veilige Proefmail-functie:* Met de knop **"Testmail naar mezelf"** kan de beheerder het bericht eerst uitsluitend naar zijn/haar eigen e-mailadres sturen ter controle (voorzien van het herkenbare voorvoegsel `[PROEFMAIL]`), zonder de officiële verzendhistoriek te vervuilen.
    *   *Uitgebreide Verzendhistoriek & Audit:* Alle verzonden mededelingen worden opgeslagen in `communicatie_logs` met tijdstip, afzender, onderwerp, berichttekst en een JSON-snapshot van alle geadresseerden (inclusief naam, e-mailadres en groepen).
    *   *Strikte Tenant-Isolatie:* Lokale beheerders hebben uitsluitend inzage in de verzendhistoriek van hun eigen organisatie.
    *   *Veiligheidsvangnet voor Ontwikkeling & Tests:* Ondersteuning voor de omgevingsvariabele `MAIL_OVERRIDE_RECIPIENT` om tijdens lokale ontwikkeling te garanderen dat testmails altijd veilig naar de ontwikkelaar worden omgeleid in plaats van naar echte gebruikers. Bovendien onderdrukt het mailsysteem in geautomatiseerde testmodus (`TESTING=True`) automatisch alle uitgaande netwerkoproepen naar Brevo en SMTP tenzij deze expliciet gemockt zijn.
*   **Platformbrede Aankondigingen (`/platform/communicatie`):**
    *   Platformbeheerders kunnen centrale aankondigingen of belangrijke software-updates in één keer versturen naar alle actieve beheerders van alle aangesloten gemeenten.
    *   Centraal platform-overzicht van alle verzonden mededelingen en platformbrede historiek.

### 20. Autorisatiemodel & Veiligheid (Uitfaseren Organisatierol & Beheerdersbescherming)
*   **Volledig Uitfaseren van Legacy Organisatierollen:** Alle autorisatiecontroles (zoals `@admin_required`, `@writer_required`, inschrijfbevoegdheden in de Agenda, en gebruikershelpers `user.is_beheerder()`, `user.is_lezer()`) zijn 100% losgekoppeld van het verouderde `UserOrganisatie.rol` veld en draaien uitsluitend op basis van de dynamische Groepen & Rechten permissiematrix.
*   **Bescherming Laatste Platformbeheerder:** De allerlaatste actieve platformbeheerder in het systeem is strikt beschermd tegen uitschakelen of verwijderen via zowel UI-vergrendeling (`disabled` switch met duidelijke waarschuwing) als waterdichte server-side validatie om de continuïteit van het platformbeheer te allen tijde te waarborgen.

---

## 💻 Lokale Installatie & Setup

### 1. Omgeving voorbereiden
Zorg dat Python 3.12 geïnstalleerd is. Kloon de repository en maak een virtuele omgeving aan:

```bash
# Virtuele omgeving aanmaken
python3 -m venv venv

# Activeren
source venv/bin/activate  # Op macOS/Linux
# venv\Scripts\activate  # Op Windows

# Dependencies installeren (productie)
pip install -r requirements.txt

# Of inclusief test- en ontwikkeltools (pytest):
pip install -r requirements-dev.txt
```

### 2. Environment Variables configureren
Maak een `.env` bestand aan in de root op basis van `.env.example`:

```env
FLASK_APP=app.py
FLASK_ENV=development
SECRET_KEY=je-geheime-sleutel
DATABASE_URL=sqlite:///digidokters.db
```

### 3. Database initialiseren & Seeden
Voer de database-migraties uit om de SQLite-database aan te maken en vul deze met standaard seed-data (organisatie, standaard keuzelijsten en beheerder):

```bash
flask db upgrade
flask seed
```

*De standaard admin-inloggegevens na seeding zijn:*
*   **E-mailadres:** `digidokters.admin@gmail.com`
*   **Wachtwoord:** `Digidokter2024!`

### 4. Applicatie starten
Start de lokale ontwikkelserver:

```bash
flask run
```
Ga naar `http://127.0.0.1:5000` in je browser.

---

## 📊 CSV Import Gebruiken

Om een CSV-bestand met historische aanwezigheden in te lezen, gebruik je het import-script. Zorg dat je virtuele omgeving actief is:

```bash
python scripts/import_agenda.py "csv/aanwezigheden Digidokters - archief aanwezigheden.csv"
```

*Je kunt optioneel een andere database-URL (`--db`) of een specifieke organisatie (`--organisatie`) als parameter meegeven:*
```bash
python scripts/import_agenda.py "pad/naar/bestand.csv" --organisatie digidokters --db "sqlite:///digidokters.db"
```

Zie de volledige [Handleiding: Agenda Import Script](file:///Users/mark/Python/Digidokters/scripts/import_agenda.md) voor meer informatie over datum- en uurformaten.

---

## 🧪 Unit Tests Uitvoeren

Het platform is uitgerust met een geautomatiseerde test-suite van **412 tests** verdeeld over 46 testbestanden die draaien op een in-memory SQLite database. **Elk afzonderlijk bestand in het project heeft een test coverage van minstens 80%**, met een totale projectdekking van **89%**.

**Met pytest (aanbevolen):**
```bash
./venv/bin/pytest
```

**Met coverage rapport:**
```bash
./venv/bin/pytest --cov=. --cov-report=term-missing
```

**Met Python unittest:**
```bash
python -m unittest discover -s tests
```

### 📋 Overzicht van de Unit Test Suite (412 tests)

| # | Testbestand | Aantal Tests | Dekkingsgebied / Beschrijving |
|---|---|:---:|---|
| 1 | `tests/test_admin_routes.py` | 15 | Gebruikersbeheer CRUD, automatische rol-afleiding uit groepen, platformbeheerder in/uitschakelen & bescherming laatste superadmin, wachtwoordwijzigingen, multi-tenant isolatie, audit logs & backup/restore |
| 2 | `tests/test_agenda_lock_and_audit.py` | 11 | Pessimistische locking bij gelijktijdig bewerken van agenda-items, time-outs, automatische vrijgave en audit-logging van gekoppelde digidokters |
| 3 | `tests/test_agenda_routes.py` | 8 | Agenda items toevoegen/wijzigen/verwijderen, activiteitstypes, datumbereik, terugkerende reeksen en sortering |
| 4 | `tests/test_agenda_view.py` | 3 | Weergave van agenda items, weekdagweergave en attentiebanners voor openstaande evaluaties van aanwezige digidokters |
| 5 | `tests/test_ai_classifier_extended.py` | 8 | Extended tests voor Gemini AI-classificatie, fallback-mechanismen, error-handling en context-injectie |
| 6 | `tests/test_app_coverage.py` | 9 | Testdekking voor applicatie-initialisatie, helpers, globale context processors, CLI-commando's en error handlers |
| 7 | `tests/test_app_documents.py` | 4 | Centrale, gedeelde platformdocumenten en globale mappenstructuur |
| 8 | `tests/test_audit.py` | 6 | Logging van mutaties op database-entiteiten, filtering op datum/gebruiker/tabel, sorteerbare kolommen en alfabetische filter-dropdowns |
| 9 | `tests/test_auth.py` | 15 | Authenticatie, inloggen, logout, wachtwoordreset & verificatiecodes, wachtwoordwissel-dwang, organisatieselectie met menubehoud & groepsnaamweergave |
| 10 | `tests/test_backup_handler.py` | 6 | Volledige backupgeneratie met eager loading, JSON-herstel van alle entiteiten en mappings, fallbacks voor optionele blokken en veilige transactierollback |
| 11 | `tests/test_communicatie.py` | 19 | Interne & platform communicatie, broadcast e-mails over alle organisaties (beheerders, alle gebruikers of medewerkers), proefmail naar mezelf, JSON-snapshots van ontvangers, modelmethodes & strikte tenant-isolatie |
| 12 | `tests/test_consultatie_locaties.py` | 7 | Consultatielocaties markeren, sticky sessiekeuze bij balieformulier "Nieuw bezoek" |
| 13 | `tests/test_decorators_extended.py` | 4 | Toegangsbeheerdecorators (admin_required, actief_required, platform_admin_required, writer_required) inclusief edge cases |
| 14 | `tests/test_deelnemers.py` | 21 | Deelnemersbeheer CRUD, vlag `registreer_deelnemers` op activiteitstypes, realtime LOV keuzelijst, postcode, leeftijdscategorie (LOV) en toestel (LOV), AJAX snel toevoegen en inline pop-up modal, capaciteitsbeheer (`max_deelnemers`), validatie tegen overschrijden en verlagen onder ingeschreven deelnemers, delete-blokkering van gekoppelde stamgegevens, agendalijst-indicatoren, 4e statistieken-tab (`Activiteiten & Deelnemers`) en backup/restore |
| 15 | `tests/test_demo_account.py` | 7 | Demonstratie-omgeving (organisatie 'Demo', demo accounts lezer/medewerker/beheerder met paswoord 'digidokters', realistische transactiedata, 1-klik reset en demo-banner) |
| 16 | `tests/test_digidokter_email.py` | 7 | E-mailvalidatie, duplicatiecontroles en uniekheid voor digidokters |
| 17 | `tests/test_document_renderer.py` | 31 | In-browser rendering van Word (DOCX/ODT), Excel (XLSX), Markdown, platte tekst en code, paginering, syntax highlighting, sanitization en snippets |
| 18 | `tests/test_document_search.py` | 3 | Full-text content search binnen documenten (PDF, DOCX, ODT, XLSX, TXT) en context-snippets |
| 19 | `tests/test_documents_routes.py` | 7 | Mappen- en documentbeheer per organisatie, versiebeheer (v1, v2...), uploaden/downloaden |
| 20 | `tests/test_email_templates_multitenant.py` | 7 | Meertalige e-mailsjablonen per tenant, custom overrides en fallback naar fabrieksinstellingen |
| 21 | `tests/test_evaluations.py` | 18 | Evaluatieformulieren, dynamische vragenlijsteditor, token uitnodigingen en herinneringsmails |
| 22 | `tests/test_evaluations_extended.py` | 10 | In-app evaluaties invullen, validatie tegen dubbele inzendingen en statusoverzichten |
| 23 | `tests/test_feedback.py` | 9 | Gebruikersfeedback ("Voorstel"/"Foutje?"), stemmen met duimpjes (+1/-1), reacties en schermafbeeldingen |
| 24 | `tests/test_feedback_notifications.py` | 8 | Notificatiestromen bij nieuwe feedbackitems en reacties, multi-comment notificaties en markeren als gelezen |
| 25 | `tests/test_functies.py` | 5 | Vrijwilligersfuncties (Digidokter, Digihelper, Lesgever) CRUD, rangschikking en toekenning |
| 26 | `tests/test_gender_identity.py` | 5 | Dynamische genderidentiteiten CRUD en selectie bij bezoekenregistratie |
| 27 | `tests/test_groups_and_permissions.py` | 14 | Dynamisch RBAC, fijnmazige permissiematrix per module, multi-groep resolutie, multi-tenant isolatie & bescherming Platformbeheerders |
| 28 | `tests/test_helpers.py` | 7 | Helperfuncties voor datumformattering, slug-generatie, invoervalidatie en tekstopschoning |
| 29 | `tests/test_herkomst.py` | 3 | Herkomst stamgegevens lifecycle en toegangscontrole |
| 30 | `tests/test_import_export.py` | 3 | Data-export (Excel/CSV) met AI-vraagclassificaties, exportfilters, validaties en toegang tot importlogs |
| 31 | `tests/test_import_handler.py` | 9 | Valideren en parsen van import-bestanden, data-conversie, validatiefouten en kolom-toewijzingen |
| 32 | `tests/test_mail_extended.py` | 12 | Brevo API integratie, template rendering, foutafhandeling en fallback scenario's |
| 33 | `tests/test_ping.py` | 2 | Healthcheck en connectivity endpoints voor monitoring |
| 34 | `tests/test_platform.py` | 9 | Platformbeheer, koppelingen beheren met filters & wildcards, centrale sjabloonorganisatie, cascade delete en organisatie lifecycle |
| 35 | `tests/test_platform_dashboard_and_templates.py` | 5 | Platformdashboard metrieken, aanpasbare e-mailsjablonen met dynamische tags en live preview |
| 36 | `tests/test_platform_monitor.py` | 11 | Systeemmonitor dashboard onder Platformbeheer, gezondheidscontroles, live sessietracking, telemetrie en foutenbeheer |
| 37 | `tests/test_postcode_registratie.py` | 5 | Optionele postcoderegistratie per organisatie (`registreer_postcode`), Beheer > Instellingen, snelkeuze-chips, statistieken (Tab 1), CSV-export en backup/restore |
| 38 | `tests/test_quick_registration.py` | 6 | Touch balieformulier "Nieuw bezoek", sessie-context, sneltags, validatie en lezersblokkering |
| 39 | `tests/test_registrations.py` | 9 | Consultatieregistraties overzicht, filtering en sortering, detailweergave met AI-resultaten, formuliervalidaties en veilig wissen |
| 40 | `tests/test_resultaten.py` | 10 | Stamgegeven Resultaten CRUD, statusfilters, veilige verwijdering, conditionele weergave in registratieformulieren, statistieken, CSV/Excel export filter en multi-tenant isolatie |
| 41 | `tests/test_stamgegevens_delete.py` | 6 | Veilige verwijdering van stamgegevens met integriteitscontroles |
| 42 | `tests/test_stamgegevens_filter.py` | 10 | Statusfilters (alle/actief/inactief) op alle 9 stamgegevenstabellen |
| 43 | `tests/test_stamgegevens_mapping.py` | 8 | Alias mapping van legacy leeftijdscategorieën en toestellen naar standaardcategorieën, plus stamgegevens controller helpers |
| 44 | `tests/test_text_extractor_extended.py` | 11 | Tekstextractie uit PDF, Word (DOCX/ODT), Excel (XLSX) en TXT, snippet-generatie en encoding handling |
| 45 | `tests/test_user_delete_and_sorting.py` | 10 | Gebruikers veilig verwijderen/ontkoppelen, multi-tenant bescherming en tabel-sorteringen |
| 46 | `tests/test_vraagcategorieen.py` | 9 | 10 gestandaardiseerde vraagcategorieën, asynchrone AI-classificaties (Gemini), batch-analyse en statistieken |
| **Totaal** | **46 testsuites** | **412 tests** | **100% geslaagd** |

---

## 🌐 Productie & Deployment (Render.com)

Het platform is geconfigureerd om direct te deployen naar Render.com.
*   **Build-commando:** `pip install -r requirements.txt && flask db upgrade && flask seed`
*   **Start-commando:** `gunicorn app:app`
*   **Database:** PostgreSQL (Render PostgreSQL add-on). De `DATABASE_URL` omgevingsvariabele wordt door Render automatisch gekoppeld.
*   **AI-integratie:** Voeg in het Render Dashboard onder **Environment Variables** de variabele `GEMINI_API_KEY` toe voor automatische vraagcategorisatie via Google Gemini AI.
*   **Historische AI-seeding:** Voer eenmalig in de Render Shell `flask seed-vragenanalyse` uit om alle historische consultaties te analyseren.


