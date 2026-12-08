"""Tests voor de Demo-omgeving (Demo-organisatie, demo gebruikers, seed data, reset functionaliteit en banner)."""

import os
from tests.base import BaseTestCase, TEST_PASSWORD_HASH
from extensions import db
from models.user import User
from models.organisatie import Organisatie, UserOrganisatie
from models.group import Group, UserGroup
from models.registration import Registration
from models.agenda import AgendaItem
from models.deelnemer import Deelnemer
from models.evaluation import EvaluationResponse
from werkzeug.security import check_password_hash, generate_password_hash
from utils.demo_seed import (
    reset_demo_organisation, get_or_create_demo_organisation
)


class TestDemoAccount(BaseTestCase):
    def setUp(self):
        super().setUp()
        # Maak eventueel Sjabloon organisatie aan om te testen dat master data hiervan overgenomen wordt
        self.sjabloon_org = Organisatie(naam="Sjabloon", slug="sjabloon", actief=True)
        db.session.add(self.sjabloon_org)
        db.session.commit()

        # Maak een platformbeheerder aan voor platform tests
        self.platform_admin = User(
            naam="PlatformAdminTest",
            email="platform@test.be",
            wachtwoord_hash=generate_password_hash("password123"),
            rol="platformbeheerder",
            actief=True,
            moet_wachtwoord_wijzigen=False
        )
        db.session.add(self.platform_admin)
        db.session.commit()

    def test_demo_organisation_creation_and_seeding(self):
        """Test dat reset_demo_organisation de Demo organisatie, stamgegevens en 3 gebruikers correct aanmaakt."""
        demo_org = reset_demo_organisation()
        self.assertIsNotNone(demo_org)
        self.assertEqual(demo_org.naam, "Demo")
        self.assertEqual(demo_org.slug, "demo")
        self.assertTrue(demo_org.actief)
        self.assertTrue(demo_org.is_demo)

        # Controleer de 3 demo accounts
        lezer = User.query.filter_by(email="lezer@example.com").first()
        self.assertIsNotNone(lezer)
        self.assertEqual(lezer.naam, "Demo Lezer")
        self.assertTrue(check_password_hash(lezer.wachtwoord_hash, "digidokters"))
        self.assertFalse(lezer.moet_wachtwoord_wijzigen)
        self.assertTrue(lezer.actief)

        # Controleer groepslidmaatschap van lezer
        lezer_groepen = lezer.get_groepen_voor_organisatie(demo_org.id)
        self.assertEqual([g.naam for g in lezer_groepen], ["Lezers"])

        medewerker = User.query.filter_by(email="medewerker@example.com").first()
        self.assertIsNotNone(medewerker)
        self.assertEqual(medewerker.naam, "Demo Medewerker")
        self.assertTrue(check_password_hash(medewerker.wachtwoord_hash, "digidokters"))
        self.assertFalse(medewerker.moet_wachtwoord_wijzigen)
        medewerker_groepen = medewerker.get_groepen_voor_organisatie(demo_org.id)
        self.assertEqual([g.naam for g in medewerker_groepen], ["Medewerkers"])

        beheerder = User.query.filter_by(email="beheerder@example.com").first()
        self.assertIsNotNone(beheerder)
        self.assertEqual(beheerder.naam, "Demo Beheerder")
        self.assertTrue(check_password_hash(beheerder.wachtwoord_hash, "digidokters"))
        self.assertFalse(beheerder.moet_wachtwoord_wijzigen)
        beheerder_groepen = beheerder.get_groepen_voor_organisatie(demo_org.id)
        self.assertEqual([g.naam for g in beheerder_groepen], ["Beheerders"])

        # Controleer dat alle demo digidokters gekoppeld zijn aan een gebruiker
        from models.digidokter import Digidokter
        demo_digidokters = Digidokter.query.filter_by(organisatie_id=demo_org.id).all()
        self.assertEqual(len(demo_digidokters), 5)
        for dd in demo_digidokters:
            self.assertIsNotNone(dd.user_id, f"Digidokter {dd.naam} heeft geen user_id")

        # Controleer dat extra vrijwilligers een random paswoord hebben (niet 'digidokters')
        for extra_email in ("sophie.martens@example.com", "luc.debacker@example.com", "katrien.peeters@example.com"):
            extra_user = User.query.filter_by(email=extra_email).first()
            self.assertIsNotNone(extra_user)
            self.assertTrue(extra_user.actief)
            self.assertFalse(extra_user.moet_wachtwoord_wijzigen)
            self.assertFalse(check_password_hash(extra_user.wachtwoord_hash, "digidokters"))
            self.assertEqual([g.naam for g in extra_user.get_groepen_voor_organisatie(demo_org.id)], ["Medewerkers"])

    def test_demo_seed_data_richness(self):
        """Test dat er realistische seed data aanwezig is: registraties, agenda, deelnemers en evaluaties."""
        demo_org = reset_demo_organisation()

        # Registraties
        registraties = Registration.query.filter_by(organisatie_id=demo_org.id).all()
        self.assertGreaterEqual(len(registraties), 10)
        self.assertTrue(any(r.registratienummer.startswith("DEMO-") for r in registraties))
        self.assertTrue(any("Itsme" in r.onderwerp for r in registraties))

        # Agenda items
        agenda_items = AgendaItem.query.filter_by(organisatie_id=demo_org.id).all()
        self.assertGreaterEqual(len(agenda_items), 4)

        # Deelnemers
        deelnemers = Deelnemer.query.filter_by(organisatie_id=demo_org.id).all()
        self.assertGreaterEqual(len(deelnemers), 5)
        self.assertTrue(any(d.naam == "Maria Wouters" for d in deelnemers))

        # Evaluaties
        evaluaties = EvaluationResponse.query.filter_by(organisatie_id=demo_org.id).all()
        self.assertGreaterEqual(len(evaluaties), 1)

    def test_demo_users_login_and_banner(self):
        """Test inloggen als lezer, medewerker en beheerder met paswoord 'digidokters' en de demo banner."""
        demo_org = reset_demo_organisation()

        # 1. Inloggen als lezer
        resp_lezer = self.login("lezer@example.com", "digidokters")
        self.assertEqual(resp_lezer.status_code, 200)
        content_lezer = resp_lezer.get_data(as_text=True)
        # Moet direct ingelogd zijn bij Demo zonder verplicht wachtwoord wijzigen
        self.assertIn("Ingelogd bij Demo", content_lezer)
        self.assertIn("Demo-omgeving:", content_lezer)
        self.assertIn("Dit is een demonstratie-organisatie om de app uit te proberen", content_lezer)
        self.logout()

        # 2. Inloggen als medewerker
        resp_medewerker = self.login("medewerker@example.com", "digidokters")
        self.assertEqual(resp_medewerker.status_code, 200)
        content_medewerker = resp_medewerker.get_data(as_text=True)
        self.assertIn("Ingelogd bij Demo", content_medewerker)
        self.assertIn("Demo-omgeving:", content_medewerker)
        self.logout()

        # 3. Inloggen als beheerder
        resp_beheerder = self.login("beheerder@example.com", "digidokters")
        self.assertEqual(resp_beheerder.status_code, 200)
        content_beheerder = resp_beheerder.get_data(as_text=True)
        self.assertIn("Ingelogd bij Demo", content_beheerder)
        self.assertIn("Demo-omgeving:", content_beheerder)
        self.logout()

    def test_platform_admin_reset_demo_button(self):
        """Test dat een platformbeheerder met één klik de Demo organisatie kan resetten."""
        demo_org = reset_demo_organisation()

        # Voeg een extra registratie toe om wijziging/vervuiling te simuleren
        extra_reg = Registration(
            registratienummer="BOGUS-9999",
            client="Vervuiling Test",
            onderwerp="Tijdelijke testvraag",
            leeftijdscategorie_id=Registration.query.filter_by(organisatie_id=demo_org.id).first().leeftijdscategorie_id,
            toestel_id=Registration.query.filter_by(organisatie_id=demo_org.id).first().toestel_id,
            digidokter_id=Registration.query.filter_by(organisatie_id=demo_org.id).first().digidokter_id,
            organisatie_id=demo_org.id
        )
        db.session.add(extra_reg)
        db.session.commit()
        self.assertIsNotNone(Registration.query.filter_by(registratienummer="BOGUS-9999").first())

        # Log in als platformbeheerder
        self.login("platform@test.be", "password123")

        # Voer de reset uit via POST /platform/demo/reset
        resp = self.client.post('/platform/demo/reset', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        content = resp.get_data(as_text=True)
        self.assertIn('succesvol gereset naar de standaard demonstratiegegevens', content)

        # Controleer dat de extra registratie weg is en de standaard seed data hersteld is
        self.assertIsNone(Registration.query.filter_by(registratienummer="BOGUS-9999").first())
        self.assertGreaterEqual(Registration.query.filter_by(organisatie_id=demo_org.id).count(), 10)

    def test_regular_user_cannot_reset_demo(self):
        """Test dat een niet-platformbeheerder (zelfs lokale demo beheerder) de reset endpoint niet kan aanroepen."""
        reset_demo_organisation()
        self.login("beheerder@example.com", "digidokters")

        resp = self.client.post('/platform/demo/reset', follow_redirects=True)
        self.assertIn("U heeft geen toegang tot deze pagina.", resp.get_data(as_text=True))

    def test_demo_organisation_protected_against_deletion(self):
        """Test dat de organisatie Demo beschermd is tegen verwijdering door een platformbeheerder."""
        demo_org = reset_demo_organisation()
        self.login("platform@test.be", "password123")

        resp = self.client.post(f'/platform/organisaties/{demo_org.id}/verwijderen', follow_redirects=True)
        self.assertIn('is een beschermde systeemorganisatie en kan niet worden gewist.', resp.get_data(as_text=True))
        self.assertIsNotNone(db.session.get(Organisatie, demo_org.id))

    def test_cli_reset_demo(self):
        """Test het CLI commando 'flask reset-demo'."""
        runner = self.app.test_cli_runner()
        result = runner.invoke(args=['reset-demo'])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("succesvol gereset met standaard testdata", result.output)
