from flask import Flask, send_from_directory, render_template, flash
from config import Config
from extensions import db, migrate, login_manager, csrf, limiter
import os
from sqlalchemy.engine import Engine
from sqlalchemy import event


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    # Enkel uitvoeren op SQLite databaseverbindingen
    if 'sqlite' in str(type(dbapi_connection)).lower():
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass
        cursor.close()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Extensions
    db.init_app(app)
    from utils.audit import register_audit_listeners
    register_audit_listeners(db)
    
    migrate.init_app(app, db)

    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    # Flask-Login configuratie
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Gelieve in te loggen om deze pagina te bekijken.'
    login_manager.login_message_category = 'warning'

    # Maak upload/log mappen aan
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['IMPORT_LOG_FOLDER'], exist_ok=True)

    # Importeer modellen zodat Flask-Migrate ze detecteert
    from models import user, digidokter, age_category, device, registration, organisatie, activity_type, location, agenda, herkomst, evaluation, email_template, feedback, question_category, question_classification, app_document  # noqa: F401

    # Registreer blueprints
    from routes.auth import auth_bp
    from routes.registrations import reg_bp
    from routes.admin import admin_bp
    from routes.import_export import ie_bp
    from routes.stats import stats_bp
    from routes.platform import platform_bp
    from routes.agenda import agenda_bp
    from routes.documents import doc_bp
    from routes.evaluations import eval_bp
    from routes.feedback import feedback_bp
    from routes.app_documents import app_docs_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(reg_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(ie_bp)
    app.register_blueprint(stats_bp)
    app.register_blueprint(platform_bp)
    app.register_blueprint(agenda_bp)
    app.register_blueprint(doc_bp)
    app.register_blueprint(eval_bp)
    app.register_blueprint(feedback_bp)
    app.register_blueprint(app_docs_bp)

    @app.template_filter('weekdag')
    def weekdag_filter(d):
        if not d:
            return ''
        dagen = ['maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag', 'zondag']
        try:
            return dagen[d.weekday()]
        except Exception:
            return ''

    @app.context_processor
    def inject_global_template_vars():
        from models.constants import (
            FEATURE_LABELS, FEATURE_DESCRIPTIONS, ALL_FEATURES,
            ACCESS_NONE, ACCESS_READ, ACCESS_WRITE
        )
        res = {
            'feedback_meldingen': [],
            'huidige_organisatie': None,
            'is_sjabloon_org': False,
            'is_demo_org': False,
            'openstaande_evaluaties_telling': 0,
            'can_read': lambda feat: False,
            'can_write': lambda feat: False,
            'has_permission': lambda feat, lvl='read': False,
            'user_permissions': {},
            'FEATURE_LABELS': FEATURE_LABELS,
            'FEATURE_DESCRIPTIONS': FEATURE_DESCRIPTIONS,
            'ALL_FEATURES': ALL_FEATURES,
            'ACCESS_NONE': ACCESS_NONE,
            'ACCESS_READ': ACCESS_READ,
            'ACCESS_WRITE': ACCESS_WRITE
        }
        if not current_user.is_authenticated:
            return res
        try:
            from utils.feedback_tracker import get_feedback_meldingen
            from utils.tenant import get_huidige_organisatie
            from routes.evaluations import get_openstaande_evaluaties_telling_voor_user
            from utils.permissions import can_read, can_write, has_permission, get_user_permissions_voor_organisatie, is_alleen_eigen_registraties
            org_id = session.get('organisatie_id')
            res['feedback_meldingen'] = get_feedback_meldingen(current_user, org_id)
            res['openstaande_evaluaties_telling'] = get_openstaande_evaluaties_telling_voor_user(current_user, org_id)
            huidige_org = get_huidige_organisatie()
            res['huidige_organisatie'] = huidige_org
            res['is_sjabloon_org'] = bool(huidige_org and huidige_org.slug == 'sjabloon')
            res['is_demo_org'] = bool(huidige_org and (huidige_org.slug == 'demo' or getattr(huidige_org, 'is_demo', False)))
            res['db_schema'] = app.config.get('DB_SCHEMA', 'public')
            res['can_read'] = lambda feat: can_read(feat, user=current_user, org_id=org_id)
            res['can_write'] = lambda feat: can_write(feat, user=current_user, org_id=org_id)
            res['has_permission'] = lambda feat, lvl='read': has_permission(feat, lvl, user=current_user, org_id=org_id)
            res['user_permissions'] = get_user_permissions_voor_organisatie(current_user, org_id)
            res['is_alleen_eigen_registraties'] = lambda: is_alleen_eigen_registraties(user=current_user, org_id=org_id)
            return res
        except Exception:
            return res

    # Controleer de organisatie-context voor authenticated requests
    from flask import session, redirect, url_for, request, flash, g, has_request_context
    from flask_login import current_user, login_required

    def _update_user_activity():
        if current_user and current_user.is_authenticated:
            try:
                from datetime import datetime, timezone, timedelta
                now = datetime.now(timezone.utc)
                last = getattr(current_user, 'laatste_activiteit', None)
                if not last or (now - (last if last.tzinfo else last.replace(tzinfo=timezone.utc))) > timedelta(minutes=1):
                    current_user.laatste_activiteit = now
                    db.session.commit()
            except Exception:
                db.session.rollback()

    @app.before_request
    def check_organisatie_context():
        ENDPOINT_SELECT_ORG = 'auth.select_org'
        if request.endpoint:
            # Exclude statics, service worker, auth endpoints and platform endpoints
            exempt_endpoints = [
                'static',
                'service_worker',
                'ping',
                'auth.login',
                'auth.logout',
                ENDPOINT_SELECT_ORG,
                'auth.switch_organisatie',
            ]
            if request.endpoint in exempt_endpoints or request.endpoint.startswith('auth.') or request.endpoint.startswith('platform.') or request.endpoint.startswith('app_docs.'):
                if current_user.is_authenticated:
                    if current_user.rol == 'platformbeheerder':
                        from models.organisatie import Organisatie
                        g.beschikbare_organisaties = Organisatie.query.filter_by(actief=True).all()
                    if not request.endpoint.startswith('static') and request.endpoint not in ('service_worker', 'ping'):
                        _update_user_activity()
                return

        if current_user.is_authenticated:
            _update_user_activity()
            if current_user.rol == 'platformbeheerder':
                from models.organisatie import Organisatie
                g.beschikbare_organisaties = Organisatie.query.filter_by(actief=True).all()
                req_org_id = request.args.get('org_id', type=int)
                if req_org_id:
                    target_org = Organisatie.query.filter_by(id=req_org_id, actief=True).first()
                    if target_org:
                        session['organisatie_id'] = target_org.id
                        session['organisatie_naam'] = target_org.naam
                org_id = session.get('organisatie_id')
                if not org_id:
                    return redirect(url_for(ENDPOINT_SELECT_ORG, next=request.full_path))
                org = Organisatie.query.filter_by(id=org_id, actief=True).first()
                if not org:
                    session.pop('organisatie_id', None)
                    flash('De geselecteerde organisatie is niet langer actief.', 'warning')
                    return redirect(url_for(ENDPOINT_SELECT_ORG))

                # Beperkingen voor organisatie 'Sjabloon'
                if org.slug == 'sjabloon':
                    allowed_sjabloon_prefixes = (
                        'static', 'service_worker', 'ping', 'auth.', 'platform.', 'app_docs.', 'feedback.'
                    )
                    allowed_sjabloon_endpoints = (
                        'admin.leeftijdscategorieën', 'admin.leeftijdscategorie_nieuw', 'admin.leeftijdscategorie_wijzigen',
                        'admin.leeftijdscategorie_toggle', 'admin.leeftijdscategorie_volgorde', 'admin.leeftijdscategorie_verwijderen',
                        'admin.toestellen', 'admin.toestel_nieuw', 'admin.toestel_wijzigen', 'admin.toestel_toggle',
                        'admin.toestel_volgorde', 'admin.toestel_verwijderen',
                        'admin.activiteitstypes', 'admin.activiteitstype_nieuw', 'admin.activiteitstype_wijzigen',
                        'admin.activiteitstype_toggle', 'admin.activiteitstype_volgorde', 'admin.activiteitstype_verwijderen',
                        'admin.locaties', 'admin.locatie_nieuw', 'admin.locatie_wijzigen', 'admin.locatie_toggle',
                        'admin.locatie_volgorde', 'admin.locatie_verwijderen',
                        'admin.herkomsten', 'admin.herkomst_nieuw', 'admin.herkomst_wijzigen', 'admin.herkomst_toggle',
                        'admin.herkomst_volgorde', 'admin.herkomst_verwijderen',
                        'admin.genderidentiteiten', 'admin.genderidentiteit_nieuw', 'admin.genderidentiteit_wijzigen',
                        'admin.genderidentiteit_toggle', 'admin.genderidentiteit_volgorde', 'admin.genderidentiteit_verwijderen',
                        'admin.functies', 'admin.functie_nieuw', 'admin.functie_wijzigen',
                        'admin.functie_toggle', 'admin.functie_volgorde', 'admin.functie_verwijderen',
                        'admin.groepen_overzicht', 'admin.groep_nieuw', 'admin.groep_bewerken',
                        'admin.groep_verwijderen', 'admin.groep_toggle',
                        'eval.overzicht', 'eval.formulier_bewerken', 'eval.vraag_toevoegen', 'eval.vraag_bewerken',
                        'eval.vraag_verwijderen', 'eval.vraag_volgorde'
                    )
                    if request.endpoint:
                        is_allowed = any(request.endpoint.startswith(p) for p in allowed_sjabloon_prefixes) or (request.endpoint in allowed_sjabloon_endpoints)
                        if not is_allowed:
                            flash('In de organisatie "Sjabloon" kunnen enkel stamgegevens worden beheerd. Registraties, agenda-items en transacties zijn hier uitgeschakeld.', 'warning')
                            return redirect(url_for('admin.leeftijdscategorieën'))
            else:
                org_id = session.get('organisatie_id')
                if not org_id:
                    return redirect(url_for(ENDPOINT_SELECT_ORG, next=request.full_path))
                
                # Controleer of de gebruiker nog een actief lidmaatschap heeft (en geen Sjabloon-organisatie is)
                membership = next((uo for uo in current_user.user_organisaties if uo.organisatie_id == org_id and uo.actief and uo.organisatie.actief and uo.organisatie.slug != 'sjabloon'), None)
                if not membership:
                    session.pop('organisatie_id', None)
                    flash('Uw toegang tot deze organisatie is niet geldig.', 'warning')
                    return redirect(url_for(ENDPOINT_SELECT_ORG))

    # Service worker moet op root-niveau staan (niet /static/sw.js) zodat
    # zijn scope de volledige app dekt, wat vereist is voor PWA-installatie.
    @app.route('/sw.js')
    def service_worker():
        response = send_from_directory(app.static_folder, 'sw.js')
        response.headers['Content-Type'] = 'application/javascript'
        response.headers['Service-Worker-Allowed'] = '/'
        return response

    @app.route('/test-mail')
    @login_required
    def test_mail():
        from utils.decorators import platform_admin_required
        from flask import request, jsonify
        from utils.mail import verstuur_email
        
        if current_user.rol != 'platformbeheerder':
            return jsonify({'status': 'error', 'message': 'Toegang geweigerd. Enkel platformbeheerders.'}), 403
        
        recipient = request.args.get('to')
        if not recipient:
            return jsonify({
                'status': 'error',
                'message': 'Geef een ontvanger op via ?to=jouw-email@domain.com'
            }), 400

        try:
            body = 'Hallo!\n\nDit is een test e-mail verstuurd vanuit de Digidokters applicatie.'
            success, msg = verstuur_email(recipient, 'Test Mail Digidokters', body)
            
            return jsonify({
                'status': 'success',
                'message': f'{msg} (naar {recipient})'
            })
        except Exception as e:
            return jsonify({
                'status': 'error',
                'message': f'Fout bij het verzenden van e-mail: {str(e)}'
            }), 500


    @app.route('/ping')
    def ping():
        return 'OK'


    @app.after_request
    def add_security_headers(response):
        if os.environ.get('FLASK_ENV') == 'production':
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        if 'Content-Security-Policy' not in response.headers:
            response.headers['Content-Security-Policy'] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
                "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com; "
                "img-src 'self' data:; "
                "connect-src 'self';"
            )

        # Telemetrie voor paginabezoeken registreren
        try:
            if request.endpoint and response.status_code < 400 and request.method == 'GET':
                if not request.endpoint.startswith('static') and request.endpoint not in ('service_worker', 'ping'):
                    from utils.health import record_page_view
                    org_id = session.get('organisatie_id') if has_request_context() else None
                    record_page_view(request.endpoint, request.path, org_id)
        except Exception:
            pass

        return response

    # Foutafhandeling
    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        flash('Uw sessie is verlopen vanwege inactiviteit. Log opnieuw in.', 'warning')
        return redirect(url_for('auth.login'))

    @app.errorhandler(403)
    def forbidden_error(e):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def not_found_error(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(429)
    def ratelimit_handler(e):
        try:
            from utils.health import record_system_error
            org_id = session.get('organisatie_id') if has_request_context() else None
            user_label = current_user.naam if (current_user and current_user.is_authenticated) else None
            record_system_error(
                status_code=429,
                type_fout='RateLimitExceeded',
                bericht='Te veel aanvragen (429 Too Many Requests)',
                endpoint=request.endpoint,
                pad=request.path,
                methode=request.method,
                ip_adres=request.remote_addr,
                gebruiker=user_label,
                organisatie_id=org_id
            )
        except Exception:
            pass
        flash('Te veel aanvragen. Probeer het over enkele minuten opnieuw.', 'danger')
        return render_template('errors/429.html'), 429

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        real_ex = getattr(e, 'original_exception', e)
        app.logger.error(f"Internal Server Error: {real_ex}", exc_info=True)
        try:
            import traceback
            from utils.health import record_system_error
            org_id = session.get('organisatie_id') if has_request_context() else None
            user_label = current_user.naam if (current_user and current_user.is_authenticated) else None
            record_system_error(
                status_code=500,
                type_fout=type(real_ex).__name__,
                bericht=str(real_ex),
                stacktrace=traceback.format_exc(),
                endpoint=request.endpoint,
                pad=request.path,
                methode=request.method,
                ip_adres=request.remote_addr,
                gebruiker=user_label,
                organisatie_id=org_id
            )
        except Exception:
            pass
        try:
            from utils.mail import stuur_fout_email
            stuur_fout_email(500, str(real_ex), exception=real_ex)
        except Exception as mail_err:
            app.logger.error(f"Kon foutmail niet versturen: {mail_err}")
        return render_template('errors/500.html'), 500

    @app.errorhandler(Exception)
    def unhandled_exception(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            return e
        db.session.rollback()
        app.logger.error(f"Unhandled Exception: {e}", exc_info=True)
        try:
            import traceback
            from utils.health import record_system_error
            org_id = session.get('organisatie_id') if has_request_context() else None
            user_label = current_user.naam if (current_user and current_user.is_authenticated) else None
            record_system_error(
                status_code=500,
                type_fout=type(e).__name__,
                bericht=str(e),
                stacktrace=traceback.format_exc(),
                endpoint=request.endpoint,
                pad=request.path,
                methode=request.method,
                ip_adres=request.remote_addr,
                gebruiker=user_label,
                organisatie_id=org_id
            )
        except Exception:
            pass
        try:
            from utils.mail import stuur_fout_email
            stuur_fout_email(500, str(e), exception=e)
        except Exception as mail_err:
            app.logger.error(f"Kon foutmail niet versturen: {mail_err}")
        return render_template('errors/500.html'), 500

    # CLI-commando: flask seed
    @app.cli.command('seed')
    def seed():
        """Maak de standaard beheerder en initiële lijsten aan."""
        from models.organisatie import Organisatie, UserOrganisatie
        from models.user import User
        from models.digidokter import Digidokter
        from models.age_category import AgeCategory
        from models.device import Device
        from models.activity_type import ActivityType
        from models.location import Location
        from werkzeug.security import generate_password_hash

        # 0. Schoning inactieve e-mailteksten ('none', 'null', '') naar SQL NULL
        try:
            db.session.execute(db.text("UPDATE users SET email = NULL WHERE LOWER(email) IN ('none', 'null', '', 'n/a');"))
            db.session.commit()
            print('✓ E-mailadressen in database opgeschoond naar NULL')
        except Exception:
            db.session.rollback()

        # 1. Seed Organisatie
        default_org = Organisatie.query.filter_by(slug='digidokters').first()
        if not default_org:
            default_org = Organisatie(naam='Digidokters', slug='digidokters', actief=True)
            db.session.add(default_org)
            db.session.commit()
            print('✓ Standaard organisatie aangemaakt: Digidokters')
        else:
            print('Standaard organisatie bestaat al.')

        # 2. Seed Admin User
        admin_email = 'digidokters.admin@gmail.com'
        admin = User.query.filter((User.email == admin_email) | (User.naam == 'Mark')).first()
        if not admin:
            admin = User(
                naam='Mark',
                email=admin_email,
                wachtwoord_hash=generate_password_hash('Digidokter2024!'),
                rol='beheerder',  # fallback
                actief=True,
                moet_wachtwoord_wijzigen=True
            )
            db.session.add(admin)
            db.session.commit()
            print(f'✓ Admin aangemaakt: {admin_email}')
            print('  Tijdelijk wachtwoord: Digidokter2024!')
            print('  Wijzig dit wachtwoord na de eerste login!')
        else:
            print(f'Admin {admin_email} bestaat al.')

        # 3. Koppel Admin aan default org
        if not UserOrganisatie.query.filter_by(user_id=admin.id, organisatie_id=default_org.id).first():
            uo = UserOrganisatie(user_id=admin.id, organisatie_id=default_org.id, rol='beheerder', actief=True)
            db.session.add(uo)
            db.session.commit()
            print('✓ Admin gekoppeld aan standaard organisatie')

        # 4. Seed Digidokters
        if not Digidokter.query.filter_by(organisatie_id=default_org.id).first():
            for i, name in enumerate(['Mark', 'Jan', 'Els']):
                db.session.add(Digidokter(naam=name, actief=True, volgorde=i, organisatie_id=default_org.id))
            db.session.commit()
            print("✓ Digidokters geïnitialiseerd voor standaard organisatie")

        # 5. Seed Leeftijdscategorieën
        if not AgeCategory.query.filter_by(organisatie_id=default_org.id).first():
            for i, name in enumerate(['Jonger dan 18', '18 - 30', '31 - 60', '60+']):
                db.session.add(AgeCategory(naam=name, actief=True, volgorde=i, organisatie_id=default_org.id))
            db.session.commit()
            print("✓ Leeftijdscategorieën geïnitialiseerd voor standaard organisatie")

        # 6. Seed Toestellen
        if not Device.query.filter_by(organisatie_id=default_org.id).first():
            for i, name in enumerate([
                'Smartphone Android',
                'Smartphone iPhone',
                'Tablet Android',
                'iPad',
                'Laptop Windows',
                'MacBook',
                'Ander toestel'
            ]):
                db.session.add(Device(naam=name, actief=True, volgorde=i, organisatie_id=default_org.id))
            db.session.commit()
            print("✓ Toestellen geïnitialiseerd voor standaard organisatie")

        # 7. Seed Activiteitstypes
        if not ActivityType.query.filter_by(organisatie_id=default_org.id).first():
            for i, name in enumerate(['Digidokters', 'Digicafé', 'Lunchvergadering']):
                db.session.add(ActivityType(naam=name, actief=True, volgorde=i, organisatie_id=default_org.id))
            db.session.commit()
            print("✓ Activiteitstypes geïnitialiseerd voor standaard organisatie")

        # 8. Seed Locaties
        if not Location.query.filter_by(organisatie_id=default_org.id).first():
            for i, name in enumerate(['Bib Londerzeel', 'Buurttafel', 'Brouwerij De Palm']):
                db.session.add(Location(naam=name, actief=True, volgorde=i, organisatie_id=default_org.id))
            db.session.commit()
            print("✓ Locaties geïnitialiseerd voor standaard organisatie")

        # 9. Seed Herkomsten
        from models.herkomst import Herkomst
        if not Herkomst.query.filter_by(organisatie_id=default_org.id).first():
            for i, name in enumerate(['Mond-tot-mond', 'Website', 'Sociale media', 'Flyer/Affiche', 'Gemeenteblad', 'Andere']):
                db.session.add(Herkomst(naam=name, actief=True, volgorde=i, organisatie_id=default_org.id))
            db.session.commit()
            print("✓ Herkomsten geïnitialiseerd voor standaard organisatie")

        # 10. Seed Genderidentiteit (Man, Vrouw) voor alle organisaties indien ontbrekend
        from models.gender_identity import GenderIdentity
        alle_orgs = Organisatie.query.all()
        for org in alle_orgs:
            if not GenderIdentity.query.filter_by(organisatie_id=org.id).first():
                for i, name in enumerate(['Man', 'Vrouw']):
                    db.session.add(GenderIdentity(naam=name, actief=True, volgorde=i, organisatie_id=org.id))
        db.session.commit()
        print("✓ Genderidentiteiten geïnitialiseerd")

        # 11. Seed Vraagcategorieën (AI)
        from utils.ai_classifier import seed_standaard_categorieen
        n_cats = seed_standaard_categorieen()
        if n_cats > 0:
            print(f"✓ {n_cats} nieuwe vraagcategorieën geïnitialiseerd")

        # 12. Seed standaard mappen voor App Documentatie
        from models.app_document import AppFolder
        if AppFolder.query.count() == 0:
            admin_user = User.query.filter_by(rol='platformbeheerder').first() or User.query.first()
            if admin_user:
                for map_naam in ['Gebruikershandleidingen', 'GDPR & Security', 'Technische documentatie']:
                    db.session.add(AppFolder(naam=map_naam, aangemaakt_door_id=admin_user.id))
                db.session.commit()
                print("✓ Standaard mappen voor App Documentatie geïnitialiseerd")

        # 13. Seed Resultaten van het bezoek voor alle organisaties
        from models.resultaat import Resultaat
        standaard_resultaten = [
            'Vraag beantwoord',
            'Bezoeker komt later terug',
            'Bezoeker doorverwezen',
            'Vraag onmogelijk te beantwoorden',
            'Andere'
        ]
        for org in alle_orgs:
            if not Resultaat.query.filter_by(organisatie_id=org.id).first():
                for i, omschrijving in enumerate(standaard_resultaten):
                    db.session.add(Resultaat(omschrijving=omschrijving, actief=True, volgorde=i, organisatie_id=org.id))
        db.session.commit()
        print("✓ Resultaten van het bezoek geïnitialiseerd voor alle organisaties")

    # CLI-commando: flask create-org <naam> <slug>
    import click
    @app.cli.command('create-org')
    @click.argument('naam')
    @click.argument('slug')
    def create_org_cli(naam, slug):
        """Maak een nieuwe organisatie aan."""
        from models.organisatie import Organisatie
        if Organisatie.query.filter_by(slug=slug).first():
            print(f'Fout: Organisatie met slug "{slug}" bestaat al.')
            return
        org = Organisatie(naam=naam, slug=slug, actief=True)
        db.session.add(org)
        db.session.commit()
        
        from utils.tenant import seed_organisatie_defaults
        seed_organisatie_defaults(org.id)
        
        print(f'✓ Organisatie "{naam}" aangemaakt met slug "{slug}" (met standaard data)')

    @app.cli.command('clean-audit-logs')
    def clean_audit_logs():
        """Verwijder audit logs ouder dan 365 dagen."""
        from datetime import datetime, timedelta, timezone
        from models.audit import AuditLog
        grens = datetime.now(timezone.utc) - timedelta(days=365)
        try:
            aantal = AuditLog.query.filter(AuditLog.timestamp < grens).delete()
            db.session.commit()
            print(f'✓ Succesvol {aantal} oude audit logs verwijderd.')
        except Exception as e:
            db.session.rollback()
            print(f'Fout bij verwijderen: {str(e)}')

    @app.cli.command('seed-vraagcategorieen')
    def seed_vraagcategorieen():
        """Zorg dat de standaard 10 vraagcategorieën bestaan in de database."""
        from utils.ai_classifier import seed_standaard_categorieen
        n = seed_standaard_categorieen()
        print(f'✓ {n} nieuwe vraagcategorieën toegevoegd.')

    @app.cli.command('seed-vragenanalyse')
    def seed_vragenanalyse():
        """Classificeer alle ongeclassificeerde consultaties met Gemini AI."""
        from utils.ai_classifier import seed_retroactieve_classificaties
        print("Starten van retroactieve classificatie met Gemini AI...")
        def progress(done, total):
            print(f"  -> Voortgang: {done}/{total} consultaties verwerkt ({done/total*100:.1f}%)")
        verwerkt, fouten = seed_retroactieve_classificaties(batch_size=25, progress_callback=progress)
        print(f"✓ Voltooid: {verwerkt} consultaties geclassificeerd, {fouten} mislukt.")

    @app.cli.command('reset-demo')
    def reset_demo_cli():
        """Reset de Demo-organisatie naar de standaard testgegevens."""
        from utils.demo_seed import reset_demo_organisation
        org = reset_demo_organisation()
        print(f"✓ Organisatie '{org.naam}' (slug='{org.slug}') succesvol gereset met standaard testdata.")

    # Synchroniseer tabellen en bestaande gebruikers als Digidokter bij het opstarten
    with app.app_context():
        try:
            db.create_all()

            from models.gender_identity import GenderIdentity
            from models.functie import Functie
            from models.organisatie import Organisatie
            for org in Organisatie.query.all():
                if not GenderIdentity.query.filter_by(organisatie_id=org.id).first():
                    for i, name in enumerate(['Man', 'Vrouw']):
                        db.session.add(GenderIdentity(naam=name, actief=True, volgorde=i, organisatie_id=org.id))
                if not Functie.query.filter_by(organisatie_id=org.id).first():
                    for i, name in enumerate(['Digidokter', 'Digihelper', 'Lesgever']):
                        db.session.add(Functie(naam=name, actief=True, volgorde=i, organisatie_id=org.id))
            db.session.commit()
        except Exception:
            db.session.rollback()

        try:
            try:
                db.session.execute(db.text("ALTER TABLE users ADD COLUMN telefoonnummer VARCHAR(30)"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE digidokters ADD COLUMN user_id INTEGER REFERENCES users(id)"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE locations ADD COLUMN gebruikt_voor_consultaties BOOLEAN DEFAULT FALSE NOT NULL"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE registrations ADD COLUMN locatie_id INTEGER REFERENCES locations(id)"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE groups ADD COLUMN alleen_eigen_registraties BOOLEAN DEFAULT FALSE NOT NULL"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE organisaties ADD COLUMN is_demo BOOLEAN DEFAULT FALSE NOT NULL"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE organisaties ADD COLUMN registreer_postcode BOOLEAN DEFAULT FALSE NOT NULL"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            try:
                db.session.execute(db.text("ALTER TABLE registrations ADD COLUMN postcode VARCHAR(20)"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            from models.organisatie import UserOrganisatie
            from models.digidokter import Digidokter
            from models.user import User
            unlinked_dds = Digidokter.query.filter(Digidokter.user_id == None).all()
            for dd in unlinked_dds:
                u = User.query.filter(
                    db.func.lower(User.naam) == db.func.lower(dd.naam),
                    User.email != None,
                    User.email != ''
                ).first()
                if u:
                    dd.user_id = u.id

            memberships = UserOrganisatie.query.all()
            synced = 0
            for m in memberships:
                existing = Digidokter.query.filter_by(organisatie_id=m.organisatie_id, user_id=m.user_id).first()
                if not existing:
                    existing_by_name = Digidokter.query.filter_by(organisatie_id=m.organisatie_id, naam=m.user.naam).first()
                    if existing_by_name:
                        existing_by_name.user_id = m.user_id
                    else:
                        max_volgorde = db.session.query(db.func.max(Digidokter.volgorde)).filter_by(organisatie_id=m.organisatie_id).scalar() or 0
                        dd = Digidokter(naam=m.user.naam, user_id=m.user_id, actief=True, volgorde=max_volgorde + 1, organisatie_id=m.organisatie_id)
                        db.session.add(dd)
                        synced += 1
            db.session.commit()
            if synced > 0:
                print(f"✓ Synchronisatie: {synced} gebruikers gesynchroniseerd als Digidokter")
        except Exception:
            pass

    return app


app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5051))
    app.run(host='0.0.0.0', port=port, debug=True)