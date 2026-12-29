"""Tests voor optionele postcoderegistratie per organisatie (opt-in toggle, formulieren, snelkeuze-chips, statistieken, export en backup)."""

from datetime import date
from tests.base import BaseTestCase, TEST_PASSWORD_HASH
from extensions import db
from models.user import User
from models.organisatie import Organisatie
from models.registration import Registration
from models.digidokter import Digidokter
from models.age_category import AgeCategory
from models.device import Device
from utils.backup_handler import maak_backup, herstel_backup
from utils.export_handler import exporteer_csv


class TestPostcodeRegistratie(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.platform_admin = User(
            naam="PlatformAdminPostcode",
            email="pb_postcode@test.be",
            wachtwoord_hash=TEST_PASSWORD_HASH,
            rol="platformbeheerder",
            actief=True,
            moet_wachtwoord_wijzigen=False
        )
        db.session.add(self.platform_admin)
        db.session.commit()

    def _maak_basis_stamgegevens(self):
        dd = Digidokter.query.filter_by(organisatie_id=self.org.id).first()
        ac = AgeCategory.query.filter_by(organisatie_id=self.org.id).first()
        dev = Device.query.filter_by(organisatie_id=self.org.id).first()
        return dd, ac, dev

    def test_standaard_uitgeschakeld_voor_organisatie(self):
        """Standaard is registreer_postcode False en wordt het veld niet getoond op formulieren of statistieken."""
        self.assertFalse(self.org.registreer_postcode)
        self.login("admin@test.com", "password123")

        resp_add = self.client.get('/registraties/nieuw')
        self.assertEqual(resp_add.status_code, 200)
        self.assertNotIn('name="postcode"', resp_add.get_data(as_text=True))

        resp_snel = self.client.get('/registraties/snel')
        self.assertEqual(resp_snel.status_code, 200)
        self.assertNotIn('name="postcode"', resp_snel.get_data(as_text=True))

        resp_stats = self.client.get('/statistieken')
        self.assertEqual(resp_stats.status_code, 200)
        self.assertNotIn('Spreiding per Postcode', resp_stats.get_data(as_text=True))

    def test_platformbeheerder_kan_postcode_vlag_instellen(self):
        """Platformbeheerder kan registreer_postcode activeren en deactiveren via organisatie_wijzigen."""
        self.login("pb_postcode@test.be", "password123")
        resp = self.client.post(f'/platform/organisaties/{self.org.id}/wijzig', data={
            'naam': self.org.naam,
            'slug': self.org.slug,
            'actief': 'on',
            'registreer_postcode': 'on'
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        db.session.refresh(self.org)
        self.assertTrue(self.org.registreer_postcode)

        # Opnieuw uitschakelen
        self.client.post(f'/platform/organisaties/{self.org.id}/wijzig', data={
            'naam': self.org.naam,
            'slug': self.org.slug,
            'actief': 'on'
        }, follow_redirects=True)
        db.session.refresh(self.org)
        self.assertFalse(self.org.registreer_postcode)

    def test_lokale_beheerder_kan_postcode_vlag_instellen_via_beheer_instellingen(self):
        """Lokale beheerder kan registreer_postcode voor eigen organisatie wijzigen; medewerker niet."""
        # Medewerker krijgt geen toegang
        self.login("tim@test.com", "password123")
        resp_med = self.client.get('/beheer/instellingen', follow_redirects=True)
        self.assertIn('U heeft geen toegang tot deze pagina.', resp_med.get_data(as_text=True))
        self.logout()

        # Lokale beheerder kan wel aanpassen
        self.login("admin@test.com", "password123")
        resp_get = self.client.get('/beheer/instellingen')
        self.assertEqual(resp_get.status_code, 200)
        self.assertIn('Postcode registreren bij bezoeken', resp_get.get_data(as_text=True))

        resp_post = self.client.post('/beheer/instellingen', data={
            'registreer_postcode': 'on'
        }, follow_redirects=True)
        self.assertEqual(resp_post.status_code, 200)
        self.assertIn('Organisatie-instellingen opgeslagen.', resp_post.get_data(as_text=True))
        db.session.refresh(self.org)
        self.assertTrue(self.org.registreer_postcode)

        # En weer uitzetten
        self.client.post('/beheer/instellingen', data={}, follow_redirects=True)
        db.session.refresh(self.org)
        self.assertFalse(self.org.registreer_postcode)

    def test_registratie_met_postcode_in_formulieren_en_snelkeuze_chips(self):
        """Wanneer geactiveerd wordt postcode getoond, opgeslagen, bewerkt en als snelkeuze-chip aangeboden."""
        self.org.registreer_postcode = True
        db.session.commit()
        dd, ac, dev = self._maak_basis_stamgegevens()

        self.login("admin@test.com", "password123")

        # 1. Nieuw via /registraties/nieuw
        resp_add_get = self.client.get('/registraties/nieuw')
        self.assertIn('name="postcode"', resp_add_get.get_data(as_text=True))

        resp_add_post = self.client.post('/registraties/nieuw', data={
            'datum': str(date.today()),
            'client': 'Jan P.',
            'postcode': '1840',
            'digidokter_id': dd.id,
            'nieuwe_klant': 'ja',
            'onderwerp': 'Itsme activeren',
            'leeftijdscategorie_id': ac.id,
            'toestel_id': dev.id,
        }, follow_redirects=True)
        self.assertEqual(resp_add_post.status_code, 200)
        reg = Registration.query.filter_by(organisatie_id=self.org.id, client='Jan P.').first()
        self.assertIsNotNone(reg)
        self.assertEqual(reg.postcode, '1840')

        # 2. Snelle registratie toont nu 1840 als snelkeuze-chip
        resp_snel_get = self.client.get('/registraties/snel')
        html_snel = resp_snel_get.get_data(as_text=True)
        self.assertIn('name="postcode"', html_snel)
        self.assertIn('data-postcode="1840"', html_snel)

        # 3. Snelle registratie zonder postcode blijft perfect werken (optioneel)
        resp_snel_post = self.client.post('/registraties/snel', data={
            'datum': str(date.today()),
            'client': 'Marie V.',
            'postcode': '',
            'digidokter_id': dd.id,
            'nieuwe_klant': 'nee',
            'onderwerp': 'WhatsApp vraag',
            'leeftijdscategorie_id': ac.id,
            'toestel_id': dev.id,
            'actie': 'overzicht'
        }, follow_redirects=True)
        self.assertEqual(resp_snel_post.status_code, 200)
        reg2 = Registration.query.filter_by(organisatie_id=self.org.id, client='Marie V.').first()
        self.assertIsNotNone(reg2)
        self.assertIsNone(reg2.postcode)

        # 4. Bewerken via /registraties/<id>/wijzig
        resp_edit = self.client.post(f'/registraties/{reg.id}/wijzig', data={
            'datum': str(reg.datum),
            'client': reg.client,
            'postcode': '9255',
            'digidokter_id': dd.id,
            'nieuwe_klant': 'ja',
            'onderwerp': reg.onderwerp,
            'leeftijdscategorie_id': ac.id,
            'toestel_id': dev.id,
        }, follow_redirects=True)
        self.assertEqual(resp_edit.status_code, 200)
        db.session.refresh(reg)
        self.assertEqual(reg.postcode, '9255')

        # 5. Detailweergave & lijstweergave
        resp_view = self.client.get(f'/registraties/{reg.id}')
        self.assertIn('9255', resp_view.get_data(as_text=True))

        resp_list = self.client.get('/registraties?zoek=9255')
        self.assertIn('Jan P.', resp_list.get_data(as_text=True))

    def test_statistieken_export_en_backup_met_postcode(self):
        """Test postcode-spreiding in Tab 1 statistieken, CSV export en backup/restore."""
        self.org.registreer_postcode = True
        db.session.commit()
        dd, ac, dev = self._maak_basis_stamgegevens()

        r1 = Registration(
            registratienummer=f"{date.today().year}-0001",
            datum=date.today(),
            client="Bezoeker A",
            postcode="1840",
            digidokter_id=dd.id,
            leeftijdscategorie_id=ac.id,
            toestel_id=dev.id,
            onderwerp="Test 1",
            organisatie_id=self.org.id
        )
        r2 = Registration(
            registratienummer=f"{date.today().year}-0002",
            datum=date.today(),
            client="Bezoeker B",
            postcode="1840",
            digidokter_id=dd.id,
            leeftijdscategorie_id=ac.id,
            toestel_id=dev.id,
            onderwerp="Test 2",
            organisatie_id=self.org.id
        )
        r3 = Registration(
            registratienummer=f"{date.today().year}-0003",
            datum=date.today(),
            client="Bezoeker C",
            postcode="9255",
            digidokter_id=dd.id,
            leeftijdscategorie_id=ac.id,
            toestel_id=dev.id,
            onderwerp="Test 3",
            organisatie_id=self.org.id
        )
        db.session.add_all([r1, r2, r3])
        db.session.commit()

        self.login("admin@test.com", "password123")

        # Statistieken Tab 1 toont postcode-spreiding
        resp_stats = self.client.get('/statistieken')
        html = resp_stats.get_data(as_text=True)
        self.assertIn('Spreiding per Postcode', html)
        self.assertIn('1840', html)
        self.assertIn('9255', html)

        # Ook als optie later wordt uitgeschakeld blijven historische postcode-stats zichtbaar
        self.org.registreer_postcode = False
        db.session.commit()
        resp_stats_hist = self.client.get('/statistieken')
        self.assertIn('Spreiding per Postcode', resp_stats_hist.get_data(as_text=True))

        # CSV export bevat Postcode kolom
        with self.app.test_request_context('/'):
            from flask import session
            session['organisatie_id'] = self.org.id
            csv_bytes = exporteer_csv()
            csv_text = csv_bytes.decode('utf-8-sig')
            self.assertIn('Postcode', csv_text)
            self.assertIn('1840', csv_text)
            self.assertIn('9255', csv_text)

        # Backup & Restore behoudt postcode
        import io
        import json
        backup = maak_backup(self.org.id)
        reg_backup = next(r for r in backup['registrations'] if r['client'] == 'Bezoeker A')
        self.assertEqual(reg_backup['postcode'], '1840')

        Registration.query.filter_by(organisatie_id=self.org.id).delete()
        db.session.commit()
        stream = io.BytesIO(json.dumps(backup).encode('utf-8'))
        ok, msg = herstel_backup(self.org.id, stream, self.admin_user.id)
        self.assertTrue(ok, msg)
        restored = Registration.query.filter_by(organisatie_id=self.org.id, client='Bezoeker A').first()
        self.assertIsNotNone(restored)
        self.assertEqual(restored.postcode, '1840')
