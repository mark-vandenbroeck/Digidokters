from datetime import datetime, timezone
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from flask_login import login_required, current_user
from extensions import db
from models.organisatie import Organisatie, UserOrganisatie
from models.user import User
from models.registration import Registration
from models.digidokter import Digidokter
from models.agenda import AgendaItem
from models.email_template import EmailTemplate, ensure_default_email_templates
from models.question_category import QuestionCategory
from models.question_classification import QuestionClassification
from models.herkomst import Herkomst
from models.gender_identity import GenderIdentity
from models.functie import Functie
from utils.ai_classifier import seed_standaard_categorieen
from sqlalchemy import func, extract
from utils.decorators import platform_admin_required

platform_bp = Blueprint('platform', __name__, url_prefix='/platform')

@platform_bp.route('/dashboard')
@login_required
@platform_admin_required
def dashboard():
    ensure_default_email_templates()

    # Jaarfilter
    geselecteerd_jaar = request.args.get('jaar', 'alle').strip()

    # Haal alle jaren op waarin registraties zijn gedaan
    beschikbare_jaren_tuples = (
        db.session.query(extract('year', Registration.datum).label('jr'))
        .distinct()
        .order_by(extract('year', Registration.datum).desc())
        .all()
    )
    beschikbare_jaren = [int(j[0]) for j in beschikbare_jaren_tuples if j[0] is not None]

    # Basis platform tellers
    total_orgs = Organisatie.query.count()
    active_orgs = Organisatie.query.filter_by(actief=True).count()
    total_users = User.query.count()
    total_links = UserOrganisatie.query.count()

    # 1. Totaal aantal consultaties (excl. 'sjabloon' organisatie)
    reg_query = Registration.query.join(Organisatie, Registration.organisatie_id == Organisatie.id).filter(Organisatie.slug != 'sjabloon')
    if geselecteerd_jaar != 'alle':
        try:
            jaar_int = int(geselecteerd_jaar)
            reg_query = reg_query.filter(extract('year', Registration.datum) == jaar_int)
        except ValueError:
            geselecteerd_jaar = 'alle'

    total_consultaties = reg_query.count()

    # 2. Aantal actieve vrijwilligers (Digidokters) over aangesloten gemeenten heen
    active_volunteers = Digidokter.query.join(Organisatie, Digidokter.organisatie_id == Organisatie.id).filter(
        Organisatie.slug != 'sjabloon',
        Digidokter.actief == True
    ).count()

    unique_active_volunteers = db.session.query(Digidokter.naam).join(
        Organisatie, Digidokter.organisatie_id == Organisatie.id
    ).filter(
        Organisatie.slug != 'sjabloon',
        Digidokter.actief == True
    ).distinct().count()

    # 3. Totaal aantal geplande/uitgevoerde sessies
    total_sessions = AgendaItem.query.join(Organisatie, AgendaItem.organisatie_id == Organisatie.id).filter(
        Organisatie.slug != 'sjabloon'
    ).count()

    # 4. Spreiding over gemeenten / organisaties
    alle_organisaties = Organisatie.query.order_by(Organisatie.naam).all()

    consultaties_per_org_query = (
        db.session.query(Registration.organisatie_id, func.count(Registration.id))
        .join(Organisatie, Registration.organisatie_id == Organisatie.id)
    )
    if geselecteerd_jaar != 'alle':
        consultaties_per_org_query = consultaties_per_org_query.filter(extract('year', Registration.datum) == int(geselecteerd_jaar))
    consultaties_map = dict(consultaties_per_org_query.group_by(Registration.organisatie_id).all())

    vrijwilligers_map = dict(
        db.session.query(Digidokter.organisatie_id, func.count(Digidokter.id))
        .filter(Digidokter.actief == True)
        .group_by(Digidokter.organisatie_id)
        .all()
    )

    sessies_map = dict(
        db.session.query(AgendaItem.organisatie_id, func.count(AgendaItem.id))
        .group_by(AgendaItem.organisatie_id)
        .all()
    )

    gebruikers_map = dict(
        db.session.query(UserOrganisatie.organisatie_id, func.count(UserOrganisatie.id))
        .filter(UserOrganisatie.actief == True)
        .group_by(UserOrganisatie.organisatie_id)
        .all()
    )

    gemeenten_statistieken = []
    for org in alle_organisaties:
        c_count = consultaties_map.get(org.id, 0)
        v_count = vrijwilligers_map.get(org.id, 0)
        s_count = sessies_map.get(org.id, 0)
        u_count = gebruikers_map.get(org.id, 0)
        percentage = round((c_count / total_consultaties * 100), 1) if total_consultaties > 0 else 0

        gemeenten_statistieken.append({
            'id': org.id,
            'naam': org.naam,
            'slug': org.slug,
            'actief': org.actief,
            'is_sjabloon': org.slug == 'sjabloon',
            'consultaties': c_count,
            'vrijwilligers': v_count,
            'sessies': s_count,
            'gebruikers': u_count,
            'percentage': percentage
        })

    # Sorteer op aantal consultaties (aflopend), daarna op naam (sjabloon onderaan)
    gemeenten_statistieken.sort(key=lambda x: (x['is_sjabloon'], -x['consultaties'], x['naam']))

    chart_gemeenten = [g['naam'] for g in gemeenten_statistieken if not g['is_sjabloon']]
    chart_consultaties = [g['consultaties'] for g in gemeenten_statistieken if not g['is_sjabloon']]
    chart_vrijwilligers = [g['vrijwilligers'] for g in gemeenten_statistieken if not g['is_sjabloon']]

    return render_template(
        'platform/dashboard.html',
        total_orgs=total_orgs,
        active_orgs=active_orgs,
        total_users=total_users,
        total_links=total_links,
        total_consultaties=total_consultaties,
        active_volunteers=active_volunteers,
        unique_active_volunteers=unique_active_volunteers,
        total_sessions=total_sessions,
        gemeenten_statistieken=gemeenten_statistieken,
        geselecteerd_jaar=geselecteerd_jaar,
        beschikbare_jaren=beschikbare_jaren,
        chart_gemeenten=chart_gemeenten,
        chart_consultaties=chart_consultaties,
        chart_vrijwilligers=chart_vrijwilligers
    )

# --- Organisaties CRUD ---

@platform_bp.route('/organisaties')
@login_required
@platform_admin_required
def organisaties():
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'

    query = Organisatie.query
    if status_filter == 'actief':
        query = query.filter(Organisatie.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(Organisatie.actief == False)

    orgs = query.order_by(Organisatie.naam).all()
    return render_template('platform/organisaties.html', organisaties=orgs, status_filter=status_filter)

@platform_bp.route('/organisaties/nieuw', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def organisatie_nieuw():
    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        slug = request.form.get('slug', '').strip().lower()
        actief = request.form.get('actief') == 'on'
        registreer_postcode = request.form.get('registreer_postcode') == 'on'

        if not naam or not slug:
            flash('Naam en slug zijn verplicht.', 'danger')
            return render_template('platform/organisatie_form.html', actie='Nieuw', org=None)

        if Organisatie.query.filter_by(slug=slug).first():
            flash('Er bestaat al een organisatie met deze slug.', 'danger')
            return render_template('platform/organisatie_form.html', actie='Nieuw', org=None, form_data=request.form)

        org = Organisatie(naam=naam, slug=slug, actief=actief, registreer_postcode=registreer_postcode)
        db.session.add(org)
        db.session.commit()
        
        from utils.tenant import seed_organisatie_defaults
        seed_organisatie_defaults(org.id)
        
        flash(f'Organisatie {naam} aangemaakt.', 'success')
        return redirect(url_for('platform.organisaties'))

    return render_template('platform/organisatie_form.html', actie='Nieuw', org=None)

@platform_bp.route('/organisaties/<int:org_id>/wijzig', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def organisatie_wijzigen(org_id):
    org = db.get_or_404(Organisatie, org_id)

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        slug = request.form.get('slug', '').strip().lower()
        org.actief = request.form.get('actief') == 'on' if org.id != 1 else True
        org.registreer_postcode = request.form.get('registreer_postcode') == 'on'

        if not naam or not slug:
            flash('Naam en slug zijn verplicht.', 'danger')
            return render_template('platform/organisatie_form.html', actie='Wijzigen', org=org)

        existing = Organisatie.query.filter_by(slug=slug).first()
        if existing and existing.id != org.id:
            flash('Er bestaat al een andere organisatie met deze slug.', 'danger')
            return render_template('platform/organisatie_form.html', actie='Wijzigen', org=org, form_data=request.form)

        org.naam = naam
        org.slug = slug
        db.session.commit()
        flash(f'Organisatie {naam} bijgewerkt.', 'success')
        return redirect(url_for('platform.organisaties'))

    return render_template('platform/organisatie_form.html', actie='Wijzigen', org=org)

@platform_bp.route('/organisaties/<int:org_id>/toggle')
@login_required
@platform_admin_required
def organisatie_toggle(org_id):
    org = db.get_or_404(Organisatie, org_id)
    if org.id == 1:
        flash('De default organisatie kan niet worden gedeactiveerd.', 'warning')
        return redirect(url_for('platform.organisaties'))
    org.actief = not org.actief
    db.session.commit()
    status = 'geactiveerd' if org.actief else 'gedeactiveerd'
    flash(f'Organisatie {org.naam} {status}.', 'info')
    return redirect(url_for('platform.organisaties'))


@platform_bp.route('/organisaties/<int:org_id>/verwijderen', methods=['POST'])
@login_required
@platform_admin_required
def organisatie_verwijderen(org_id):
    """Wist een organisatie en alle geassocieerde data permanent."""
    org = db.get_or_404(Organisatie, org_id)
    if org.id == 1 or org.slug in ('sjabloon', 'demo') or getattr(org, 'is_demo', False):
        flash(f'De organisatie "{org.naam}" is een beschermde systeemorganisatie en kan niet worden gewist.', 'danger')
        return redirect(url_for('platform.organisaties'))

    org_naam = org.naam

    from models.registration import Registration
    from models.agenda import AgendaItem, agenda_digidokters
    from models.digidokter import Digidokter
    from models.activity_type import ActivityType
    from models.location import Location
    from models.device import Device
    from models.age_category import AgeCategory
    from models.herkomst import Herkomst
    from models.gender_identity import GenderIdentity
    from models.resultaat import Resultaat
    from models.document import Document, Folder
    from models.evaluation import EvaluationForm, EvaluationQuestion, EvaluationResponse, EvaluationInvitation
    from models.audit import AuditLog

    # 1. Evaluatiedata
    EvaluationResponse.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    agenda_ids = [item.id for item in AgendaItem.query.filter_by(organisatie_id=org_id).all()]
    if agenda_ids:
        EvaluationInvitation.query.filter(EvaluationInvitation.agenda_item_id.in_(agenda_ids)).delete(synchronize_session=False)

    form_ids = [f.id for f in EvaluationForm.query.filter_by(organisatie_id=org_id).all()]
    if form_ids:
        EvaluationQuestion.query.filter(EvaluationQuestion.form_id.in_(form_ids)).delete(synchronize_session=False)

    EvaluationForm.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 2. Agenda-items en aanwezigheden
    if agenda_ids:
        db.session.execute(
            agenda_digidokters.delete().where(agenda_digidokters.c.agenda_item_id.in_(agenda_ids))
        )
    AgendaItem.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 3. Registraties
    Registration.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 4. Documenten en Mappen
    Document.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    folders = Folder.query.filter_by(organisatie_id=org_id).all()
    for f in folders:
        f.parent_id = None
    db.session.flush()
    Folder.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 5. Stamgegevens
    Digidokter.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    ActivityType.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Location.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Device.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    AgeCategory.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Herkomst.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    GenderIdentity.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Functie.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Resultaat.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 6. Audit Logs
    AuditLog.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 6b. Feedback data (SEC-08: Cascade cleanup)
    from models.feedback import FeedbackItem, FeedbackVote, FeedbackComment
    fb_ids = [f.id for f in FeedbackItem.query.filter_by(organisatie_id=org_id).all()]
    if fb_ids:
        FeedbackVote.query.filter(FeedbackVote.feedback_id.in_(fb_ids)).delete(synchronize_session=False)
        FeedbackComment.query.filter(FeedbackComment.feedback_id.in_(fb_ids)).delete(synchronize_session=False)
    FeedbackItem.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 7. Gebruikerskoppelingen & Wees-gebruikers opruimen
    user_links = UserOrganisatie.query.filter_by(organisatie_id=org_id).all()
    user_ids_to_check = [link.user_id for link in user_links]
    UserOrganisatie.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    db.session.flush()

    for uid in user_ids_to_check:
        u = db.session.get(User, uid)
        if u and u.rol != 'platformbeheerder':
            other_links = UserOrganisatie.query.filter_by(user_id=uid).count()
            if other_links == 0:
                db.session.delete(u)

    # 8. Sessie herstel
    if session.get('organisatie_id') == org_id:
        default_org = db.session.get(Organisatie, 1)
        if default_org:
            session['organisatie_id'] = default_org.id
            session['organisatie_naam'] = default_org.naam

    # 9. Organisatie zelf verwijderen
    db.session.delete(org)
    db.session.commit()

    flash(f'Organisatie "{org_naam}" en alle bijbehorende gegevens zijn definitief gewist.', 'success')
    return redirect(url_for('platform.organisaties'))


@platform_bp.route('/demo/reset', methods=['POST'])
@login_required
@platform_admin_required
def demo_reset():
    """Reset de Demo-organisatie naar standaard seed data."""
    from utils.demo_seed import reset_demo_organisation
    demo_org = None
    try:
        demo_org = reset_demo_organisation()
        flash(f'De organisatie "{demo_org.naam}" is succesvol gereset naar de standaard demonstratiegegevens.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Fout bij het resetten van de Demo-organisatie: {str(e)}', 'danger')

    referrer = request.referrer
    if referrer and ('/platform' in referrer or session.get('organisatie_id') == getattr(demo_org, 'id', None)):
        return redirect(referrer)
    return redirect(url_for('platform.organisaties'))


# --- Koppelingen ---

@platform_bp.route('/koppelingen', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def koppelingen():
    from models.group import Group, UserGroup
    from utils.permissions import seed_standaard_groepen_voor_organisatie

    if request.method == 'POST':
        user_id = request.form.get('user_id', type=int)
        organisatie_id = request.form.get('organisatie_id', type=int)
        groep_namen = request.form.getlist('groep_namen')
        rol = request.form.get('rol', '').strip()
        actief = request.form.get('actief') == 'on'

        if not user_id or not organisatie_id:
            flash('Gebruiker en organisatie zijn verplicht.', 'danger')
            return redirect(url_for('platform.koppelingen'))

        user = db.session.get(User, user_id)
        org = db.session.get(Organisatie, organisatie_id)

        if not user or not org:
            flash('Ongeldige gebruiker of organisatie.', 'danger')
            return redirect(url_for('platform.koppelingen'))

        if org.slug == 'sjabloon' and user.rol != 'platformbeheerder':
            flash('Enkel platformbeheerders hebben toegang tot de Sjabloon-organisatie.', 'danger')
            return redirect(url_for('platform.koppelingen'))

        # Check of koppeling al bestaat
        existing = UserOrganisatie.query.filter_by(user_id=user_id, organisatie_id=organisatie_id).first()
        if existing:
            flash(f'Gebruiker {user.naam} is al gekoppeld aan {org.naam}.', 'warning')
            return redirect(url_for('platform.koppelingen'))

        seed_standaard_groepen_voor_organisatie(organisatie_id)

        # Bepaal effectieve rol uit groep_namen of rol
        if 'Beheerders' in groep_namen or rol == 'beheerder':
            effective_rol = 'beheerder'
        elif ('Lezers' in groep_namen and 'Medewerkers' not in groep_namen and 'Beheerders' not in groep_namen) or rol == 'lezer':
            effective_rol = 'lezer'
        else:
            effective_rol = 'medewerker'

        uo = UserOrganisatie(
            user_id=user_id,
            organisatie_id=organisatie_id,
            rol=effective_rol,
            actief=actief
        )
        db.session.add(uo)
        db.session.flush()

        # Koppel geselecteerde groepen
        if groep_namen:
            for gnaam in groep_namen:
                grp = Group.query.filter_by(organisatie_id=organisatie_id, naam=gnaam, actief=True).first()
                if grp:
                    db.session.add(UserGroup(user_id=user_id, groep_id=grp.id, toegekend_door_id=current_user.id))
        else:
            std_naam = 'Beheerders' if effective_rol == 'beheerder' else ('Lezers' if effective_rol == 'lezer' else 'Medewerkers')
            grp = Group.query.filter_by(organisatie_id=organisatie_id, naam=std_naam, actief=True).first()
            if grp:
                db.session.add(UserGroup(user_id=user_id, groep_id=grp.id, toegekend_door_id=current_user.id))

        db.session.commit()
        flash(f'Gebruiker {user.naam} succesvol gekoppeld aan {org.naam}.', 'success')
        return redirect(url_for('platform.koppelingen'))

    sort_by = request.args.get('sort_by', 'gebruiker').strip()
    direction = request.args.get('direction', 'asc').strip()
    filter_gebruiker = request.args.get('gebruiker', '').strip()
    filter_organisatie_id = request.args.get('organisatie_id', '').strip()
    filter_groep = request.args.get('groep', '').strip()
    filter_rol = request.args.get('rol', '').strip()
    filter_status = request.args.get('status', '').strip()

    query = UserOrganisatie.query.join(User, UserOrganisatie.user_id == User.id).join(Organisatie, UserOrganisatie.organisatie_id == Organisatie.id)

    # Filter op gebruiker (met wildcard ondersteuning: * en ? worden omgezet naar % en _)
    if filter_gebruiker:
        has_wildcard = any(c in filter_gebruiker for c in ['*', '?', '%', '_'])
        pattern = filter_gebruiker.replace('*', '%').replace('?', '_')
        if not has_wildcard:
            pattern = f"%{pattern}%"
        query = query.filter(db.or_(User.naam.ilike(pattern), User.email.ilike(pattern)))

    # Filter op organisatie
    if filter_organisatie_id and filter_organisatie_id.isdigit():
        query = query.filter(UserOrganisatie.organisatie_id == int(filter_organisatie_id))

    # Filter op groep
    if filter_groep:
        query = query.filter(
            UserOrganisatie.user_id.in_(
                db.session.query(UserGroup.user_id)
                .join(Group, UserGroup.groep_id == Group.id)
                .filter(
                    Group.organisatie_id == UserOrganisatie.organisatie_id,
                    Group.actief == True,
                    Group.naam == filter_groep
                )
            )
        )
    elif filter_rol in ['medewerker', 'beheerder', 'lezer']:
        query = query.filter(UserOrganisatie.rol == filter_rol)

    # Filter op status
    if filter_status == 'actief':
        query = query.filter(UserOrganisatie.actief == True)
    elif filter_status == 'inactief':
        query = query.filter(UserOrganisatie.actief == False)

    if sort_by == 'organisatie':
        order_col = Organisatie.naam.desc() if direction == 'desc' else Organisatie.naam.asc()
    elif sort_by == 'email':
        order_col = User.email.desc() if direction == 'desc' else User.email.asc()
    elif sort_by == 'rol':
        order_col = UserOrganisatie.rol.desc() if direction == 'desc' else UserOrganisatie.rol.asc()
    elif sort_by == 'status':
        order_col = UserOrganisatie.actief.desc() if direction == 'desc' else UserOrganisatie.actief.asc()
    else:  # sort_by == 'gebruiker'
        order_col = User.naam.desc() if direction == 'desc' else User.naam.asc()

    links = query.order_by(order_col).all()
    all_users = User.query.order_by(User.naam).all()
    all_orgs = Organisatie.query.filter(Organisatie.slug != 'sjabloon').order_by(Organisatie.naam).all()
    available_group_names = [r[0] for r in db.session.query(Group.naam).filter(Group.actief == True).distinct().order_by(Group.naam).all()]
    if not available_group_names:
        available_group_names = ['Beheerders', 'Medewerkers', 'Lezers']

    return render_template(
        'platform/koppelingen.html',
        links=links,
        users=all_users,
        organisaties=all_orgs,
        sort_by=sort_by,
        direction=direction,
        filter_gebruiker=filter_gebruiker,
        filter_organisatie_id=filter_organisatie_id,
        filter_groep=filter_groep,
        filter_status=filter_status,
        available_group_names=available_group_names
    )

@platform_bp.route('/koppelingen/<int:link_id>/toggle')
@login_required
@platform_admin_required
def koppeling_toggle(link_id):
    uo = db.get_or_404(UserOrganisatie, link_id)
    # Beveiliging: de eerste beheerder op de eerste organisatie niet deactiveren
    if uo.user_id == 1 and uo.organisatie_id == 1:
        flash('De default beheerkoppeling kan niet worden gedeactiveerd.', 'warning')
        return redirect(url_for('platform.koppelingen'))

    uo.actief = not uo.actief
    db.session.commit()
    status = 'geactiveerd' if uo.actief else 'gedeactiveerd'
    flash(f'Koppeling voor {uo.user.naam} bij {uo.organisatie.naam} {status}.', 'info')
    return redirect(url_for('platform.koppelingen'))

@platform_bp.route('/koppelingen/<int:link_id>/ontkoppelen', methods=['POST'])
@login_required
@platform_admin_required
def koppeling_verwijderen(link_id):
    uo = db.get_or_404(UserOrganisatie, link_id)
    if uo.user_id == 1 and uo.organisatie_id == 1:
        flash('De default beheerkoppeling kan niet worden verwijderd.', 'warning')
        return redirect(url_for('platform.koppelingen'))

    db.session.delete(uo)
    db.session.commit()
    flash(f'Koppeling voor {uo.user.naam} bij {uo.organisatie.naam} verwijderd.', 'success')
    return redirect(url_for('platform.koppelingen'))


# --- E-mailsjablonen Beheer ---

@platform_bp.route('/emailsjablonen')
@login_required
@platform_admin_required
def emailsjablonen():
    ensure_default_email_templates()
    templates = EmailTemplate.query.filter(EmailTemplate.organisatie_id.is_(None)).order_by(EmailTemplate.naam).all()
    return render_template('platform/emailsjablonen.html', templates=templates)


@platform_bp.route('/emailsjablonen/<int:template_id>/wijzig', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def emailsjablonen_wijzigen(template_id):
    tpl = db.get_or_404(EmailTemplate, template_id)

    if request.method == 'POST':
        onderwerp = request.form.get('onderwerp', '').strip()
        inhoud = request.form.get('inhoud', '').strip()

        if not onderwerp or not inhoud:
            flash('Onderwerp en inhoud zijn verplicht.', 'danger')
            return render_template('platform/emailsjabloon_form.html', template=tpl)

        tpl.onderwerp = onderwerp
        tpl.inhoud = inhoud
        tpl.gewijzigd_op = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'E-mailsjabloon "{tpl.naam}" succesvol opgeslagen.', 'success')
        return redirect(url_for('platform.emailsjablonen'))

    # Voorbeeldcontext voor de live preview
    sample_context = {
        'naam': 'Jan Janssens',
        'email': 'jan.janssens@example.com',
        'login_url': request.host_url.rstrip('/'),
        'wachtwoord_blok': '\nJe tijdelijke wachtwoord is: Welkom123!\nJe dient dit wachtwoord bij de eerste login onmiddellijk te wijzigen.\n',
        'contact_email': 'digidokters.admin@gmail.com',
        'activiteit': 'Digidokter Sessie',
        'datum': datetime.now().strftime('%d-%m-%Y'),
        'uur_van': '09:30',
        'uur_tot': '11:30',
        'locatie': 'Bibliotheek Hoofdfiliaal',
        'omschrijving_blok': '\nOmschrijving: Vrije inloop voor digitale vragen en ondersteuning bij eBox en Itsme.\n',
        'link': request.host_url.rstrip('/') + '/evaluaties/invullen/voorbeeld-token-12345'
    }
    preview_onderwerp, preview_inhoud = tpl.render(sample_context)

    return render_template(
        'platform/emailsjabloon_form.html',
        template=tpl,
        preview_onderwerp=preview_onderwerp,
        preview_inhoud=preview_inhoud,
        vandaag_str=sample_context['datum']
    )


@platform_bp.route('/emailsjablonen/<int:template_id>/herstel', methods=['POST'])
@login_required
@platform_admin_required
def emailsjablonen_herstellen(template_id):
    tpl = db.get_or_404(EmailTemplate, template_id)
    defaults = EmailTemplate.get_default_templates()

    if tpl.sleutel in defaults:
        default_data = defaults[tpl.sleutel]
        tpl.onderwerp = default_data['onderwerp']
        tpl.inhoud = default_data['inhoud']
        tpl.gewijzigd_op = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'Sjabloon "{tpl.naam}" is hersteld naar de standaardtekst.', 'info')
    else:
        flash(f'Geen standaardwaarden gevonden voor sjabloon "{tpl.naam}".', 'warning')

    return redirect(url_for('platform.emailsjablonen_wijzigen', template_id=tpl.id))


# ─── Vraagcategorieën (Stamgegevens) ────────────────────────────────────────

@platform_bp.route('/vraagcategorieen')
@login_required
@platform_admin_required
def vraagcategorieen():
    seed_standaard_categorieen()
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'

    # Tel gekoppelde classificaties per categorie
    subq = (
        db.session.query(
            QuestionClassification.category_id,
            func.count(QuestionClassification.id).label('aantal_vragen')
        )
        .group_by(QuestionClassification.category_id)
        .subquery()
    )
    query = (
        db.session.query(QuestionCategory, func.coalesce(subq.c.aantal_vragen, 0))
        .outerjoin(subq, QuestionCategory.id == subq.c.category_id)
    )

    if status_filter == 'actief':
        query = query.filter(QuestionCategory.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(QuestionCategory.actief == False)

    categories_with_count = (
        query
        .order_by(QuestionCategory.volgorde.asc(), QuestionCategory.naam.asc())
        .all()
    )
    return render_template('platform/vraagcategorieen.html', categories_with_count=categories_with_count, status_filter=status_filter)


@platform_bp.route('/vraagcategorieen/nieuw', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def vraagcategorie_nieuw():
    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        omschrijving = request.form.get('omschrijving', '').strip()
        actief = request.form.get('actief') == 'on'
        if not naam or not omschrijving:
            flash('Naam en omschrijving zijn verplicht.', 'danger')
            return render_template('platform/vraagcategorie_form.html', actie='Nieuw', categorie=None)
        
        bestaand = QuestionCategory.query.filter(func.lower(QuestionCategory.naam) == func.lower(naam)).first()
        if bestaand:
            flash(f'Een categorie met de naam "{naam}" bestaat al.', 'danger')
            return render_template('platform/vraagcategorie_form.html', actie='Nieuw', categorie=None)

        max_volgorde = db.session.query(func.max(QuestionCategory.volgorde)).scalar() or 0
        cat = QuestionCategory(
            naam=naam,
            omschrijving=omschrijving,
            volgorde=max_volgorde + 1,
            actief=actief
        )
        db.session.add(cat)
        db.session.commit()
        flash(f'Categorie "{naam}" succesvol toegevoegd.', 'success')
        return redirect(url_for('platform.vraagcategorieen'))

    return render_template('platform/vraagcategorie_form.html', actie='Nieuw', categorie=None)


@platform_bp.route('/vraagcategorieen/<int:cat_id>/wijzig', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def vraagcategorie_wijzigen(cat_id):
    cat = db.get_or_404(QuestionCategory, cat_id)
    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        omschrijving = request.form.get('omschrijving', '').strip()
        actief = request.form.get('actief') == 'on'
        if not naam or not omschrijving:
            flash('Naam en omschrijving zijn verplicht.', 'danger')
            return render_template('platform/vraagcategorie_form.html', actie='Wijzigen', categorie=cat)

        bestaand = QuestionCategory.query.filter(
            func.lower(QuestionCategory.naam) == func.lower(naam),
            QuestionCategory.id != cat.id
        ).first()
        if bestaand:
            flash(f'Een categorie met de naam "{naam}" bestaat al.', 'danger')
            return render_template('platform/vraagcategorie_form.html', actie='Wijzigen', categorie=cat)

        cat.naam = naam
        cat.omschrijving = omschrijving
        cat.actief = actief
        cat.gewijzigd_op = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'Categorie "{naam}" bijgewerkt.', 'success')
        return redirect(url_for('platform.vraagcategorieen'))

    return render_template('platform/vraagcategorie_form.html', actie='Wijzigen', categorie=cat)


@platform_bp.route('/vraagcategorieen/<int:cat_id>/toggle', methods=['POST'])
@login_required
@platform_admin_required
def vraagcategorie_toggle(cat_id):
    cat = db.get_or_404(QuestionCategory, cat_id)
    cat.actief = not cat.actief
    cat.gewijzigd_op = datetime.now(timezone.utc)
    db.session.commit()
    status_str = 'geactiveerd' if cat.actief else 'gedeactiveerd'
    flash(f'Categorie "{cat.naam}" is {status_str}.', 'info')
    status_param = request.args.get('status')
    if status_param and status_param in ('actief', 'inactief', 'alle'):
        return redirect(url_for('platform.vraagcategorieen', status=status_param))
    return redirect(url_for('platform.vraagcategorieen'))


@platform_bp.route('/vraagcategorieen/<int:cat_id>/verwijderen', methods=['POST'])
@login_required
@platform_admin_required
def vraagcategorie_verwijderen(cat_id):
    cat = db.get_or_404(QuestionCategory, cat_id)
    gekoppeld = QuestionClassification.query.filter_by(category_id=cat.id).count()
    if gekoppeld > 0:
        flash(f'Categorie "{cat.naam}" kan niet worden verwijderd omdat er nog {gekoppeld} vraagclassificaties aan gekoppeld zijn. Deactiveer de categorie in plaats daarvan.', 'danger')
        return redirect(url_for('platform.vraagcategorieen'))

    db.session.delete(cat)
    db.session.commit()
    flash(f'Categorie "{cat.naam}" is verwijderd.', 'success')
    return redirect(url_for('platform.vraagcategorieen'))


@platform_bp.route('/vraagcategorieen/<int:cat_id>/volgorde/<richting>')
@login_required
@platform_admin_required
def vraagcategorie_volgorde(cat_id, richting):
    cat = db.get_or_404(QuestionCategory, cat_id)
    if richting == 'omhoog':
        ander = QuestionCategory.query.filter(QuestionCategory.volgorde < cat.volgorde).order_by(QuestionCategory.volgorde.desc()).first()
    elif richting == 'omlaag':
        ander = QuestionCategory.query.filter(QuestionCategory.volgorde > cat.volgorde).order_by(QuestionCategory.volgorde.asc()).first()
    else:
        ander = None

    if ander:
        cat.volgorde, ander.volgorde = ander.volgorde, cat.volgorde
        db.session.commit()
    status_param = request.args.get('status')
    if status_param and status_param in ('actief', 'inactief', 'alle'):
        return redirect(url_for('platform.vraagcategorieen', status=status_param))
    return redirect(url_for('platform.vraagcategorieen'))


# ─── Vraagclassificaties (Gemini Resultaten) ────────────────────────────────

@platform_bp.route('/vraagclassificaties')
@login_required
@platform_admin_required
def vraagclassificaties():
    from flask_login import current_user
    page = request.args.get('page', 1, type=int)
    q = request.args.get('q', '').strip()
    cat_id = request.args.get('categorie_id', '', type=str)
    filter_onzeker = request.args.get('onzeker') == '1'
    filter_handmatig = request.args.get('handmatig') == '1'
    filter_org = request.args.get('organisatie_id', '', type=str)

    query = (
        QuestionClassification.query
        .join(Registration, QuestionClassification.registration_id == Registration.id)
        .outerjoin(QuestionCategory, QuestionClassification.category_id == QuestionCategory.id)
        .join(Organisatie, Registration.organisatie_id == Organisatie.id)
    )

    if q:
        query = query.filter(
            db.or_(
                Registration.onderwerp.ilike(f'%{q}%'),
                Registration.registratienummer.ilike(f'%{q}%'),
                QuestionClassification.toelichting.ilike(f'%{q}%')
            )
        )

    if cat_id and cat_id.isdigit():
        query = query.filter(QuestionClassification.category_id == int(cat_id))

    if filter_onzeker:
        query = query.filter(QuestionClassification.zekerheid < 0.8)

    if filter_handmatig:
        query = query.filter(QuestionClassification.is_handmatig_aangepast == True)

    if filter_org and filter_org.isdigit():
        query = query.filter(Registration.organisatie_id == int(filter_org))

    query = query.order_by(Registration.datum.desc(), Registration.id.desc())
    pagination = query.paginate(page=page, per_page=40, error_out=False)

    ongeclassificeerd_aantal = (
        Registration.query
        .outerjoin(QuestionClassification, Registration.id == QuestionClassification.registration_id)
        .filter(QuestionClassification.id.is_(None))
        .filter(Registration.onderwerp.isnot(None), Registration.onderwerp != '')
        .count()
    )

    totaal_geclassificeerd = QuestionClassification.query.count()
    categorieen = QuestionCategory.query.order_by(QuestionCategory.volgorde.asc(), QuestionCategory.naam.asc()).all()
    organisaties = Organisatie.query.filter(Organisatie.slug != 'sjabloon').order_by(Organisatie.naam.asc()).all()

    from utils.ai_classifier import get_batch_status
    batch_status = get_batch_status()

    return render_template(
        'platform/vraagclassificaties.html',
        pagination=pagination,
        classificaties=pagination.items,
        categorieen=categorieen,
        organisaties=organisaties,
        ongeclassificeerd_aantal=ongeclassificeerd_aantal,
        totaal_geclassificeerd=totaal_geclassificeerd,
        q=q,
        geselecteerde_cat=cat_id,
        filter_onzeker=filter_onzeker,
        filter_handmatig=filter_handmatig,
        geselecteerde_org=filter_org,
        batch_status=batch_status
    )


@platform_bp.route('/vraagclassificaties/<int:classif_id>/wijzig', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def vraagclassificatie_wijzigen(classif_id):
    from flask_login import current_user
    cls = db.get_or_404(QuestionClassification, classif_id)
    categorieen = QuestionCategory.query.filter_by(actief=True).order_by(QuestionCategory.volgorde.asc()).all()

    if request.method == 'POST':
        nieuwe_cat_id = request.form.get('category_id', type=int)
        toelichting = request.form.get('toelichting', '').strip()

        cls.category_id = nieuwe_cat_id
        cls.toelichting = toelichting
        cls.is_handmatig_aangepast = True
        cls.aangepast_door_id = current_user.id
        cls.gewijzigd_op = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'Classificatie voor consultatie {cls.registration.registratienummer} handmatig bijgewerkt.', 'success')
        return redirect(url_for('platform.vraagclassificaties'))

    return render_template('platform/vraagclassificatie_form.html', classificatie=cls, categorieen=categorieen)


@platform_bp.route('/vraagclassificaties/<int:classif_id>/heranalyse', methods=['POST'])
@login_required
@platform_admin_required
def vraagclassificatie_heranalyse(classif_id):
    from utils.ai_classifier import classificeer_enkele_registratie
    cls = db.get_or_404(QuestionClassification, classif_id)
    try:
        updated = classificeer_enkele_registratie(cls.registration_id)
        if updated:
            flash(f'Consultatie {cls.registration.registratienummer} opnieuw geanalyseerd met {updated.model_naam}.', 'success')
        else:
            flash('Heranalyse kon niet worden voltooid.', 'warning')
    except Exception as e:
        flash(f'Fout bij heranalyse: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('platform.vraagclassificaties'))


@platform_bp.route('/vraagclassificaties/batch-analyse', methods=['POST'])
@login_required
@platform_admin_required
def vraagclassificaties_batch_analyse():
    from utils.ai_classifier import trigger_asynchrone_batch_analyse
    try:
        started, msg = trigger_asynchrone_batch_analyse()
        if started:
            flash(msg, 'info')
        else:
            flash(msg, 'warning')
    except Exception as e:
        flash(f'Fout bij het starten van de batch-analyse: {str(e)}', 'danger')

    return redirect(url_for('platform.vraagclassificaties'))


@platform_bp.route('/vraagclassificaties/batch-status')
@login_required
@platform_admin_required
def vraagclassificaties_batch_status():
    from flask import jsonify
    from utils.ai_classifier import get_batch_status
    return jsonify(get_batch_status())


@platform_bp.route('/communicatie', methods=['GET', 'POST'])
@login_required
@platform_admin_required
def communicatie():
    """
    Platformbeheerders kunnen een aankondiging of belangrijke app-wijziging
    versturen naar beheerders, medewerkers of alle actieve gebruikers van alle actieve organisaties.
    """
    from utils.mail import verstuur_email
    from models.group import Group, UserGroup

    active_orgs = Organisatie.query.filter(Organisatie.actief == True, Organisatie.slug != 'sjabloon').all()
    active_org_ids = [org.id for org in active_orgs]

    doelgroep = (
        request.form.get('doelgroep', 'alle_beheerders')
        if request.method == 'POST'
        else request.args.get('doelgroep', 'alle_beheerders')
    ).strip()
    if doelgroep not in ('alle_beheerders', 'alle_gebruikers', 'alle_medewerkers'):
        doelgroep = 'alle_beheerders'

    # Haal alle actieve gebruikerskoppelingen op over alle actieve organisaties
    active_links = (
        db.session.query(User, Organisatie)
        .join(UserOrganisatie, User.id == UserOrganisatie.user_id)
        .join(Organisatie, UserOrganisatie.organisatie_id == Organisatie.id)
        .filter(
            UserOrganisatie.organisatie_id.in_(active_org_ids) if active_org_ids else False,
            UserOrganisatie.actief == True,
            User.actief == True,
            Organisatie.actief == True
        )
        .all()
    )

    # Bepaal per (user_id, org_id) of de gebruiker lid is van de groep 'Beheerders' of 'Platformbeheerders'
    beheerder_links = set(
        db.session.query(UserGroup.user_id, Group.organisatie_id)
        .join(Group, UserGroup.groep_id == Group.id)
        .filter(
            Group.organisatie_id.in_(active_org_ids) if active_org_ids else False,
            Group.actief == True,
            db.func.lower(Group.naam).in_(['beheerders', 'platformbeheerders'])
        )
        .all()
    )

    # Verzamel alle actieve gebruikers en hun beheerderstatus over het platform
    users_dict = {}
    zonder_email_dict = {}

    for user, org in active_links:
        is_beh_in_org = (user.id, org.id) in beheerder_links
        email = (user.email or '').strip().lower()
        if not email:
            if user.id not in zonder_email_dict:
                zonder_email_dict[user.id] = {
                    'user': user,
                    'naam': user.naam or 'Geen naam',
                    'organisaties': set(),
                    'is_beheerder': False
                }
            zonder_email_dict[user.id]['organisaties'].add(org.naam)
            if is_beh_in_org:
                zonder_email_dict[user.id]['is_beheerder'] = True
            continue

        if email not in users_dict:
            users_dict[email] = {
                'user': user,
                'email': email,
                'naam': user.naam or email,
                'organisaties': set(),
                'is_beheerder': False
            }
        users_dict[email]['organisaties'].add(org.naam)
        if is_beh_in_org:
            users_dict[email]['is_beheerder'] = True

    def _matches_doelgroep(item_dict):
        if doelgroep == 'alle_beheerders':
            return item_dict['is_beheerder']
        if doelgroep == 'alle_medewerkers':
            return not item_dict['is_beheerder']
        return True

    alle_ontvangers_count = len(users_dict)
    beheerders_count = sum(1 for d in users_dict.values() if d['is_beheerder'])
    medewerkers_count = alle_ontvangers_count - beheerders_count

    ontvangers_lijst = [
        {
            'user': data['user'],
            'email': email,
            'naam': data['naam'],
            'organisaties': sorted(list(data['organisaties'])),
            'is_beheerder': data['is_beheerder']
        }
        for email, data in users_dict.items()
        if _matches_doelgroep(data)
    ]
    ontvangers_lijst.sort(key=lambda x: (x['naam'] or '').lower())

    beheerders_zonder_email = [
        {
            'user': bdata['user'],
            'naam': bdata['naam'],
            'organisaties': sorted(list(bdata['organisaties'])),
            'is_beheerder': bdata['is_beheerder']
        }
        for bdata in zonder_email_dict.values()
        if _matches_doelgroep(bdata)
    ]
    beheerders_zonder_email.sort(key=lambda x: (x['naam'] or '').lower())

    # Verzamel alle historische communicatieberichten over het platform
    from models.communicatie import CommunicatieLog
    import json
    historiek = CommunicatieLog.query.order_by(CommunicatieLog.verzonden_op.desc()).all()

    template_ctx = dict(
        ontvangers=ontvangers_lijst,
        beheerders_zonder_email=beheerders_zonder_email,
        active_orgs=active_orgs,
        historiek=historiek,
        doelgroep=doelgroep,
        alle_ontvangers_count=alle_ontvangers_count,
        beheerders_count=beheerders_count,
        medewerkers_count=medewerkers_count,
    )

    if request.method == 'POST':
        onderwerp = (request.form.get('onderwerp') or '').strip()
        bericht = (request.form.get('bericht') or '').strip()
        actie = (request.form.get('actie') or 'verzenden').strip()

        if not onderwerp:
            flash('Onderwerp is verplicht.', 'danger')
            return render_template('platform/communicatie.html', onderwerp=onderwerp, bericht=bericht, **template_ctx)

        if not bericht:
            flash('Berichttekst is verplicht.', 'danger')
            return render_template('platform/communicatie.html', onderwerp=onderwerp, bericht=bericht, **template_ctx)

        doelgroep_labels = {
            'alle_beheerders': 'Alle actieve beheerders',
            'alle_gebruikers': 'Alle actieve gebruikers',
            'alle_medewerkers': 'Alle medewerkers & lezers',
        }
        doelgroep_label = doelgroep_labels.get(doelgroep, 'Ontvangers')

        if actie == 'test':
            test_email = current_user.email if (current_user and current_user.is_authenticated) else None
            if not test_email:
                flash('Uw gebruikersaccount heeft geen e-mailadres geconfigureerd om een testmail naar te sturen.', 'warning')
                return render_template('platform/communicatie.html', onderwerp=onderwerp, bericht=bericht, **template_ctx)
            try:
                test_onderwerp = f"[PROEFMAIL] {onderwerp}"
                test_inhoud = (
                    f"--- DIT IS EEN TEST- / PROEFMAIL ---\n"
                    f"Afzender: {current_user.naam or test_email} ({test_email})\n"
                    f"Doelgroep bij definitieve verzending: {doelgroep_label} ({len(ontvangers_lijst)} personen over {len(active_orgs)} organisaties)\n"
                    f"------------------------------------------------------------\n\n"
                    f"{bericht}"
                )
                verstuur_email([test_email], test_onderwerp, test_inhoud)
                flash(f'Proefmail succesvol verzonden naar uw eigen e-mailadres ({test_email}). Controleer uw inbox.', 'info')
            except Exception as e:
                flash(f'Fout bij versturen van test-e-mail: {str(e)}', 'danger')
            return render_template('platform/communicatie.html', onderwerp=onderwerp, bericht=bericht, **template_ctx)

        if not ontvangers_lijst:
            flash('Er zijn geen actieve ontvangers gevonden voor de gekozen doelgroep.', 'warning')
            return render_template('platform/communicatie.html', onderwerp=onderwerp, bericht=bericht, **template_ctx)

        email_adressen = [r['email'] for r in ontvangers_lijst]

        try:
            verstuur_email(email_adressen, onderwerp, bericht, als_bcc=True)

            # Bewaar in communicatie_logs met volledige metadata
            log_entry = CommunicatieLog(
                organisatie_id=None,
                afzender_id=current_user.id if current_user.is_authenticated else None,
                afzender_naam=current_user.naam or current_user.email,
                afzender_email=current_user.email,
                type='platform',
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                inhoud=bericht,
                ontvangers_json=json.dumps([{
                    'naam': r['naam'],
                    'email': r['email'],
                    'organisaties': r['organisaties']
                } for r in ontvangers_lijst]),
                aantal_ontvangers=len(email_adressen),
                status='verzonden',
                verzonden_op=datetime.now(timezone.utc)
            )
            db.session.add(log_entry)
            db.session.commit()

            flash(f'Aankondiging succesvol verzonden naar {len(email_adressen)} ontvanger(s) ({doelgroep_label.lower()}) over {len(active_orgs)} actieve organisatie(s).', 'success')
            return redirect(url_for('platform.communicatie', doelgroep=doelgroep))
        except Exception as e:
            flash(f'Fout bij versturen van e-mail: {str(e)}', 'danger')
            return render_template('platform/communicatie.html', onderwerp=onderwerp, bericht=bericht, **template_ctx)

    return render_template('platform/communicatie.html', onderwerp='', bericht='', **template_ctx)


@platform_bp.route('/communicatie/log/<int:log_id>')
@login_required
@platform_admin_required
def communicatie_log_detail(log_id):
    """Detailweergave van een verzonden communicatiebericht voor platformbeheerders."""
    from models.communicatie import CommunicatieLog
    from flask import jsonify
    log = CommunicatieLog.query.get_or_404(log_id)
    if request.is_json or request.args.get('format') == 'json':
        return jsonify({
            'id': log.id,
            'onderwerp': log.onderwerp,
            'inhoud': log.inhoud,
            'afzender_naam': log.afzender_naam,
            'afzender_email': log.afzender_email,
            'type': log.type,
            'doelgroep': log.doelgroep,
            'organisatie': log.organisatie.naam if log.organisatie else 'Alle organisaties (Platform)',
            'aantal_ontvangers': log.aantal_ontvangers,
            'verzonden_op': log.geformatteerde_datum,
            'ontvangers': log.ontvangers_lijst
        })
    return render_template('platform/communicatie_detail.html', log=log)


@platform_bp.route('/systeemmonitor')
@login_required
@platform_admin_required
def systeemmonitor():
    """Centraal dashboard voor platformbeheerders: gezondheid, live sessies, telemetrie en fouten."""
    from utils.health import get_full_platform_health, get_friendly_endpoint_label
    from models.telemetry import PageViewStat, SystemErrorLog
    from models.organisatie import Organisatie
    from models.user import User
    from datetime import datetime, date, timedelta, timezone
    from sqlalchemy import func, desc

    actieve_tab = request.args.get('tab', 'gezondheid').strip().lower()
    if actieve_tab not in ('gezondheid', 'live', 'gebruik', 'fouten'):
        actieve_tab = 'gezondheid'

    organisaties = Organisatie.query.filter(Organisatie.slug != 'sjabloon').order_by(Organisatie.naam).all()
    now_utc = datetime.now(timezone.utc)
    context = {
        'actieve_tab': actieve_tab,
        'organisaties': organisaties,
        'now_utc': now_utc,
    }

    # 1. TAB GEZONDHEID
    if actieve_tab == 'gezondheid':
        context['health'] = get_full_platform_health()

    # 2. TAB LIVE GEBRUIKERS
    elif actieve_tab == 'live':
        grens_15m = now_utc - timedelta(minutes=15)
        actieve_gebruikers = (
            User.query.filter(User.laatste_activiteit >= grens_15m)
            .order_by(User.laatste_activiteit.desc())
            .all()
        )

        vandaag_start = datetime.combine(date.today(), datetime.min.time()).replace(tzinfo=timezone.utc)
        actief_vandaag_count = User.query.filter(
            (User.laatste_activiteit >= vandaag_start) | (User.laatste_login >= vandaag_start)
        ).count()

        recente_logins = (
            User.query.filter(User.laatste_login.isnot(None))
            .order_by(User.laatste_login.desc())
            .limit(20)
            .all()
        )

        totaal_users = User.query.count()
        totaal_actieve_accounts = User.query.filter_by(actief=True).count()

        # Actieve gemeenten vandaag (op basis van gebruikers die vandaag actief waren)
        active_users_today = User.query.filter(
            (User.laatste_activiteit >= vandaag_start) | (User.laatste_login >= vandaag_start)
        ).all()
        actieve_gemeenten_vandaag = set()
        for u in active_users_today:
            for uo in u.user_organisaties:
                if uo.actief and uo.organisatie and uo.organisatie.actief and uo.organisatie.slug != 'sjabloon':
                    actieve_gemeenten_vandaag.add(uo.organisatie.naam)

        context.update({
            'actieve_gebruikers': actieve_gebruikers,
            'actief_nu_count': len(actieve_gebruikers),
            'actief_vandaag_count': actief_vandaag_count,
            'actieve_gemeenten_telling': len(actieve_gemeenten_vandaag),
            'recente_logins': recente_logins,
            'totaal_users': totaal_users,
            'totaal_actieve_accounts': totaal_actieve_accounts,
        })

    # 3. TAB PAGINAGEBRUIK & TELEMETRIE
    elif actieve_tab == 'gebruik':
        periode = request.args.get('periode', '7d').strip().lower()
        geselecteerde_org_id = request.args.get('org_id', 'alle').strip()

        vandaag = date.today()
        start_datum = None
        if periode == 'vandaag':
            start_datum = vandaag
        elif periode == '7d':
            start_datum = vandaag - timedelta(days=7)
        elif periode == '30d':
            start_datum = vandaag - timedelta(days=30)
        elif periode == 'jaar':
            start_datum = vandaag - timedelta(days=365)
        else:
            periode = 'alles'

        query = PageViewStat.query
        if start_datum:
            query = query.filter(PageViewStat.datum >= start_datum)

        if geselecteerde_org_id != 'alle':
            try:
                org_filter_id = int(geselecteerde_org_id)
                query = query.filter(PageViewStat.organisatie_id == org_filter_id)
            except ValueError:
                geselecteerde_org_id = 'alle'

        totaal_views = query.with_entities(func.sum(PageViewStat.aantal_hits)).scalar() or 0

        top_endpoints_raw = (
            query.with_entities(
                PageViewStat.endpoint,
                PageViewStat.label,
                func.sum(PageViewStat.aantal_hits).label('hits')
            )
            .group_by(PageViewStat.endpoint, PageViewStat.label)
            .order_by(desc('hits'))
            .limit(25)
            .all()
        )

        top_endpoints = []
        for ep, lbl, hits in top_endpoints_raw:
            perc = round((hits / totaal_views * 100), 1) if totaal_views > 0 else 0
            friendly = lbl or get_friendly_endpoint_label(ep)
            top_endpoints.append({
                'endpoint': ep,
                'label': friendly,
                'hits': hits,
                'percentage': perc
            })

        trend_query = (
            query.with_entities(
                PageViewStat.datum,
                func.sum(PageViewStat.aantal_hits).label('hits')
            )
            .group_by(PageViewStat.datum)
            .order_by(PageViewStat.datum.asc())
            .all()
        )
        chart_trend_labels = [row.datum.strftime('%d-%m-%Y') for row in trend_query]
        chart_trend_data = [int(row.hits) for row in trend_query]

        org_dist_query = (
            db.session.query(
                Organisatie.naam,
                func.sum(PageViewStat.aantal_hits).label('hits')
            )
            .join(Organisatie, PageViewStat.organisatie_id == Organisatie.id)
            .filter(Organisatie.slug != 'sjabloon')
        )
        if start_datum:
            org_dist_query = org_dist_query.filter(PageViewStat.datum >= start_datum)
        org_dist_rows = (
            org_dist_query.group_by(Organisatie.naam)
            .order_by(desc('hits'))
            .limit(10)
            .all()
        )
        chart_org_labels = [row.naam for row in org_dist_rows]
        chart_org_data = [int(row.hits) for row in org_dist_rows]

        context.update({
            'periode': periode,
            'geselecteerde_org_id': geselecteerde_org_id,
            'totaal_views': totaal_views,
            'top_endpoints': top_endpoints,
            'chart_trend_labels': chart_trend_labels,
            'chart_trend_data': chart_trend_data,
            'chart_org_labels': chart_org_labels,
            'chart_org_data': chart_org_data,
        })

    # 4. TAB BEVEILIGING & FOUTEN
    elif actieve_tab == 'fouten':
        status_filter = request.args.get('status', 'onopgelost').strip().lower()
        if status_filter not in ('onopgelost', 'opgelost', 'alle'):
            status_filter = 'onopgelost'

        type_filter = request.args.get('type', 'alle').strip()
        page = request.args.get('page', 1, type=int)

        err_query = SystemErrorLog.query
        if status_filter == 'onopgelost':
            err_query = err_query.filter_by(is_opgelost=False)
        elif status_filter == 'opgelost':
            err_query = err_query.filter_by(is_opgelost=True)

        if type_filter != 'alle':
            err_query = err_query.filter(SystemErrorLog.type_fout == type_filter)

        fouten_paginatie = err_query.order_by(SystemErrorLog.timestamp.desc()).paginate(
            page=page, per_page=25, error_out=False
        )

        een_dag_geleden = now_utc - timedelta(hours=24)
        onopgelost_count = SystemErrorLog.query.filter_by(is_opgelost=False).count()
        fouten_500_24u = SystemErrorLog.query.filter(
            SystemErrorLog.timestamp >= een_dag_geleden,
            SystemErrorLog.status_code == 500
        ).count()
        fouten_429_24u = SystemErrorLog.query.filter(
            SystemErrorLog.timestamp >= een_dag_geleden,
            SystemErrorLog.status_code == 429
        ).count()
        login_failed_24u = SystemErrorLog.query.filter(
            SystemErrorLog.timestamp >= een_dag_geleden,
            SystemErrorLog.type_fout == 'LoginFailed'
        ).count()

        beschikbare_types = [
            t[0] for t in db.session.query(SystemErrorLog.type_fout).distinct().all() if t[0]
        ]

        context.update({
            'status_filter': status_filter,
            'type_filter': type_filter,
            'beschikbare_types': beschikbare_types,
            'fouten_paginatie': fouten_paginatie,
            'fouten': fouten_paginatie.items,
            'onopgelost_count': onopgelost_count,
            'fouten_500_24u': fouten_500_24u,
            'fouten_429_24u': fouten_429_24u,
            'login_failed_24u': login_failed_24u,
        })

    return render_template('platform/systeemmonitor.html', **context)


@platform_bp.route('/systeemmonitor/fout/<int:error_id>/toggle-status', methods=['POST'])
@login_required
@platform_admin_required
def systeemmonitor_toggle_error(error_id):
    """Markeert een systeemfout als opgelost of onopgelost."""
    from models.telemetry import SystemErrorLog
    from flask import jsonify
    err = SystemErrorLog.query.get_or_404(error_id)
    now_utc = datetime.now(timezone.utc)
    if err.is_opgelost:
        err.is_opgelost = False
        err.opgelost_op = None
        err.opgelost_door = None
        msg = 'Fout gemarkeerd als onopgelost.'
    else:
        err.is_opgelost = True
        err.opgelost_op = now_utc
        err.opgelost_door = current_user.naam
        msg = 'Fout gemarkeerd als opgelost.'
    db.session.commit()

    if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'success': True,
            'is_opgelost': err.is_opgelost,
            'opgelost_op': err.opgelost_op.isoformat() if err.opgelost_op else None,
            'opgelost_door': err.opgelost_door,
            'message': msg
        })

    flash(msg, 'success')
    return redirect(request.referrer or url_for('platform.systeemmonitor', tab='fouten'))


@platform_bp.route('/systeemmonitor/api/gezondheid', methods=['GET'])
@login_required
@platform_admin_required
def systeemmonitor_api_gezondheid():
    """Geeft de actuele platformgezondheid terug als JSON."""
    from utils.health import get_full_platform_health
    from flask import jsonify
    health = get_full_platform_health()
    return jsonify(health)




