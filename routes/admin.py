"""Beheer routes: gebruikers, digidokters, leeftijdscategorieën, toestellen, activiteitstypes, locaties."""
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from extensions import db, limiter
from models.user import User
from models.digidokter import Digidokter
from models.age_category import AgeCategory
from models.device import Device
from models.activity_type import ActivityType
from models.location import Location
from models.deelnemer import Deelnemer
from models.herkomst import Herkomst
from models.gender_identity import GenderIdentity
from models.functie import Functie, user_functies
from models.resultaat import Resultaat
from models.registration import Registration
from models.group import Group, GroupPermission, UserGroup
from models.constants import (
    ALL_FEATURES, FEATURE_LABELS, FEATURE_DESCRIPTIONS, FEATURE_COMMUNICATIE,
    ACCESS_NONE, ACCESS_READ, ACCESS_WRITE, ACCESS_LEVELS,
    DEFAULT_GROUPS, DEFAULT_GROUP_LEZERS, DEFAULT_GROUP_MEDEWERKERS,
    DEFAULT_GROUP_BEHEERDERS, DEFAULT_GROUP_PLATFORMBEHEERDERS,
    ROLE_BEHEERDER, ROLE_PLATFORMBEHEERDER, ROLE_MEDEWERKER, ROLE_LEZER
)
from utils.decorators import admin_required, platform_admin_required, writer_required
from utils.permissions import (
    has_permission, require_permission, permission_required,
    can_read, can_write, get_default_matrix_voor_groep,
    seed_standaard_groepen_voor_organisatie
)

admin_bp = Blueprint('admin', __name__, url_prefix='/beheer')


# ─── Gebruikers ─────────────────────────────────────────────────────────────

@admin_bp.route('/gebruikers')
@login_required
@admin_required
def gebruikers():
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie
    from sqlalchemy.orm import joinedload
    org_id = get_huidige_organisatie_id()

    sort_by = request.args.get('sort_by', 'naam').strip()
    direction = request.args.get('direction', 'asc').strip()
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'

    groep_id = request.args.get('groep_id', type=int)

    # Zorg dat de groepen voor deze organisatie geseed zijn
    beschikbare_groepen = Group.query.filter_by(organisatie_id=org_id, actief=True).order_by(Group.naam).all()
    if not beschikbare_groepen:
        seed_standaard_groepen_voor_organisatie(org_id)
        beschikbare_groepen = Group.query.filter_by(organisatie_id=org_id, actief=True).order_by(Group.naam).all()

    query = (
        UserOrganisatie.query
        .options(joinedload(UserOrganisatie.user))
        .join(User, UserOrganisatie.user_id == User.id)
        .filter(UserOrganisatie.organisatie_id == org_id)
    )

    if status_filter == 'actief':
        query = query.filter(UserOrganisatie.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(UserOrganisatie.actief == False)

    if groep_id:
        geselecteerde_groep = Group.query.filter_by(id=groep_id, organisatie_id=org_id).first()
        if geselecteerde_groep:
            subq = db.select(UserGroup.user_id).where(UserGroup.groep_id == groep_id)
            query = query.filter(User.id.in_(subq))
        else:
            groep_id = None

    if sort_by == 'email':
        order_col = User.email.desc() if direction == 'desc' else User.email.asc()
    elif sort_by == 'rol':
        order_col = UserOrganisatie.rol.desc() if direction == 'desc' else UserOrganisatie.rol.asc()
    elif sort_by == 'status':
        order_col = UserOrganisatie.actief.desc() if direction == 'desc' else UserOrganisatie.actief.asc()
    elif sort_by == 'laatste_login':
        order_col = User.laatste_login.desc() if direction == 'desc' else User.laatste_login.asc()
    else:  # sort_by == 'naam'
        order_col = User.naam.desc() if direction == 'desc' else User.naam.asc()

    memberships = query.order_by(order_col).all()

    # Mapping van gebruiker naar toegekende groepen
    user_groepen_map = {m.user_id: m.user.get_groepen_voor_organisatie(org_id) for m in memberships}

    # Efficiënte SQL telling van digidokters gekoppeld aan gebruikers
    digidokter_counts = dict(
        db.session.query(Digidokter.user_id, db.func.count(Digidokter.id))
        .filter(Digidokter.user_id.isnot(None))
        .group_by(Digidokter.user_id)
        .all()
    )

    return render_template(
        'admin/users.html',
        memberships=memberships,
        beschikbare_groepen=beschikbare_groepen,
        groep_id=groep_id,
        user_groepen_map=user_groepen_map,
        digidokter_counts=digidokter_counts,
        sort_by=sort_by,
        direction=direction,
        status_filter=status_filter,
        org_id=org_id
    )


@admin_bp.route('/gebruikers/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def gebruiker_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie
    org_id = get_huidige_organisatie_id()

    beschikbare_functies = Functie.query.filter_by(organisatie_id=org_id, actief=True).order_by(Functie.volgorde).all()
    beschikbare_groepen = Group.query.filter_by(organisatie_id=org_id, actief=True).order_by(Group.naam).all()
    if not beschikbare_groepen:
        seed_standaard_groepen_voor_organisatie(org_id)
        beschikbare_groepen = Group.query.filter_by(organisatie_id=org_id, actief=True).order_by(Group.naam).all()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        email_raw = request.form.get('email', '').strip().lower()
        email = email_raw if email_raw and email_raw not in ('none', 'null', 'undefined', 'n/a', '') else None
        telefoonnummer = request.form.get('telefoonnummer', '').strip() or None
        rol = request.form.get('rol', 'medewerker')
        tijdelijk_ww = request.form.get('wachtwoord', '').strip()
        functie_ids = [int(x) for x in request.form.getlist('functie_ids') if x.isdigit()]
        groep_ids = [int(x) for x in request.form.getlist('groep_ids') if x.isdigit()]

        is_pb = request.form.get('is_platformbeheerder') == 'on' or request.form.get('rol') == 'platformbeheerder'
        if is_pb and current_user.rol != 'platformbeheerder':
            flash('U bent niet gemachtigd om de platformbeheerder rol toe te kennen.', 'danger')
            return render_template('admin/user_form.html', actie='Nieuw', user=None, membership=None, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen)

        if not naam or not email or not tijdelijk_ww:
            flash('Naam, e-mailadres en wachtwoord zijn verplicht.', 'danger')
            return render_template('admin/user_form.html', actie='Nieuw', user=None, membership=None, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen)

        # Bepaal effectieve organisatie rol
        rol_in = request.form.get('rol')
        if is_pb:
            effective_rol = 'beheerder'
        elif groep_ids:
            gekozen_groepen = Group.query.filter(Group.organisatie_id == org_id, Group.id.in_(groep_ids)).all()
            if any(g.get_permission('gebruikers') == 'schrijven' or g.naam.lower() in ('beheerders', 'beheerder') for g in gekozen_groepen):
                effective_rol = 'beheerder'
            elif all(not any(p.toegangsniveau == 'schrijven' for p in g.permissies) for g in gekozen_groepen):
                effective_rol = 'lezer'
            else:
                effective_rol = 'medewerker'
        elif rol_in:
            effective_rol = 'beheerder' if rol_in == 'platformbeheerder' else rol_in
        else:
            effective_rol = 'medewerker'

        # Check of gebruiker al bestaat globally op e-mailadres
        user = User.query.filter(db.func.lower(User.email) == email).first()
        if user:
            uo_existing = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first()
            if uo_existing:
                flash('Er bestaat al een gebruiker met dit e-mailadres in deze organisatie.', 'danger')
                return render_template('admin/user_form.html', actie='Nieuw', user=None, membership=None, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen)
            
            uo = UserOrganisatie(
                user_id=user.id,
                organisatie_id=org_id,
                rol=effective_rol,
                actief=request.form.get('actief') == 'on' if 'actief' in request.form else True
            )
            db.session.add(uo)
            if telefoonnummer and not user.telefoonnummer:
                user.telefoonnummer = telefoonnummer
            
            # Geselecteerde functies koppelen
            if functie_ids:
                gekozen = Functie.query.filter(Functie.organisatie_id == org_id, Functie.id.in_(functie_ids)).all()
                for fn in gekozen:
                    if fn not in user.functies:
                        user.functies.append(fn)

            # Groepen toewijzen
            if groep_ids:
                gekozen_groepen = Group.query.filter(Group.organisatie_id == org_id, Group.id.in_(groep_ids)).all()
                for grp in gekozen_groepen:
                    db.session.add(UserGroup(user_id=user.id, groep_id=grp.id, toegekend_door_id=current_user.id))
            else:
                target_grp = Group.query.filter(Group.organisatie_id == org_id, db.func.lower(Group.naam) == (rol.lower() + 's' if not rol.endswith('s') else rol.lower())).first() or Group.query.filter_by(organisatie_id=org_id, is_standaard=True).first()
                if target_grp:
                    db.session.add(UserGroup(user_id=user.id, groep_id=target_grp.id, toegekend_door_id=current_user.id))

            # Voeg ook toe als Digidokter
            existing_dd = Digidokter.query.filter_by(organisatie_id=org_id, naam=user.naam).first()
            if not existing_dd:
                max_volgorde = db.session.query(db.func.max(Digidokter.volgorde)).filter_by(organisatie_id=org_id).scalar() or 0
                dd = Digidokter(naam=user.naam, actief=True, volgorde=max_volgorde + 1, organisatie_id=org_id)
                db.session.add(dd)
                
            db.session.commit()
            flash(f'Bestaande gebruiker {user.naam} ({user.email}) gekoppeld aan de organisatie.', 'success')
            return redirect(url_for('admin.gebruikers'))

        user = User(
            naam=naam,
            email=email,
            telefoonnummer=telefoonnummer,
            wachtwoord_hash=generate_password_hash(tijdelijk_ww),
            rol='platformbeheerder' if is_pb else effective_rol,
            actief=True,
            moet_wachtwoord_wijzigen=True,
        )
        db.session.add(user)
        db.session.flush()

        # Geselecteerde functies koppelen
        if functie_ids:
            gekozen = Functie.query.filter(Functie.organisatie_id == org_id, Functie.id.in_(functie_ids)).all()
            for fn in gekozen:
                user.functies.append(fn)

        uo = UserOrganisatie(
            user_id=user.id,
            organisatie_id=org_id,
            rol=effective_rol,
            actief=request.form.get('actief') == 'on' if 'actief' in request.form else True
        )
        db.session.add(uo)

        # Groepen toewijzen
        if groep_ids:
            gekozen_groepen = Group.query.filter(Group.organisatie_id == org_id, Group.id.in_(groep_ids)).all()
            for grp in gekozen_groepen:
                db.session.add(UserGroup(user_id=user.id, groep_id=grp.id, toegekend_door_id=current_user.id))
        else:
            target_grp = Group.query.filter(Group.organisatie_id == org_id, db.func.lower(Group.naam) == (rol.lower() + 's' if not rol.endswith('s') else rol.lower())).first() or Group.query.filter_by(organisatie_id=org_id, is_standaard=True).first()
            if target_grp:
                db.session.add(UserGroup(user_id=user.id, groep_id=target_grp.id, toegekend_door_id=current_user.id))
        
        # Voeg ook toe als Digidokter
        existing_dd = Digidokter.query.filter_by(organisatie_id=org_id, naam=user.naam).first()
        if not existing_dd:
            max_volgorde = db.session.query(db.func.max(Digidokter.volgorde)).filter_by(organisatie_id=org_id).scalar() or 0
            dd = Digidokter(naam=user.naam, actief=True, volgorde=max_volgorde + 1, organisatie_id=org_id)
            db.session.add(dd)
            
        db.session.commit()
        
        if user.email:
            from utils.mail import stuur_welkomst_email
            success, msg = stuur_welkomst_email(user.email, user.naam, tijdelijk_ww, organisatie_id=org_id)
            if success:
                flash(f'Gebruiker {naam} aangemaakt. Welkomstmail succesvol verzonden naar {user.email}.', 'success')
            else:
                flash(f'Gebruiker {naam} aangemaakt, maar fout bij verzenden welkomstmail: {msg}', 'warning')
        else:
            flash(f'Gebruiker {naam} aangemaakt. Tijdelijk wachtwoord: {tijdelijk_ww}', 'success')
            
        return redirect(url_for('admin.gebruikers'))

    return render_template('admin/user_form.html', actie='Nieuw', user=None, membership=None, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen)


@admin_bp.route('/gebruikers/<int:user_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def gebruiker_wijzigen(user_id):
    from flask import abort
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie

    req_org_id = request.args.get('org_id', type=int)
    if current_user.rol == 'platformbeheerder' and req_org_id:
        org_id = req_org_id
    else:
        org_id = get_huidige_organisatie_id()
    
    user = db.get_or_404(User, user_id)
    membership = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first()
    if not membership and current_user.rol == 'platformbeheerder':
        membership = UserOrganisatie.query.filter_by(user_id=user.id).first()
        if membership:
            org_id = membership.organisatie_id
    if not membership:
        abort(404)
    beschikbare_functies = Functie.query.filter_by(organisatie_id=org_id).order_by(Functie.volgorde).all()
    beschikbare_groepen = Group.query.filter_by(organisatie_id=org_id, actief=True).order_by(Group.naam).all()
    if not beschikbare_groepen:
        seed_standaard_groepen_voor_organisatie(org_id)
        beschikbare_groepen = Group.query.filter_by(organisatie_id=org_id, actief=True).order_by(Group.naam).all()

    geselecteerde_groep_ids = [ug.groep_id for ug in user.user_groepen if ug.groep and ug.groep.organisatie_id == org_id]

    active_pb_count = User.query.filter(User.rol == 'platformbeheerder', User.actief == True).count()
    is_laatste_pb = (user.rol == 'platformbeheerder' and user.actief and active_pb_count <= 1)

    if request.method == 'POST':
        naam_in = request.form.get('naam', user.naam).strip()
        email_raw = request.form.get('email', '').strip().lower()
        email_in = email_raw if email_raw and email_raw not in ('none', 'null', 'undefined', 'n/a', '') else None
        telefoonnummer_in = request.form.get('telefoonnummer', '').strip() or None
        functie_ids = [int(x) for x in request.form.getlist('functie_ids') if x.isdigit()]
        groep_ids = [int(x) for x in request.form.getlist('groep_ids') if x.isdigit()]

        is_pb = request.form.get('is_platformbeheerder') == 'on' or request.form.get('rol') == 'platformbeheerder'
        if is_pb and current_user.rol != 'platformbeheerder':
            flash('U bent niet gemachtigd om de platformbeheerder rol toe te kennen.', 'danger')
            return render_template('admin/user_form.html', actie='Wijzigen', user=user, membership=membership, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen, geselecteerde_groep_ids=geselecteerde_groep_ids, is_laatste_pb=is_laatste_pb)

        if user.rol == 'platformbeheerder' and not is_pb and is_laatste_pb:
            flash('De laatste actieve platformbeheerder kan niet worden ontdaan van de platformbeheerdersrol om te voorkomen dat het platform onbeheerd raakt.', 'danger')
            return render_template('admin/user_form.html', actie='Wijzigen', user=user, membership=membership, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen, geselecteerde_groep_ids=geselecteerde_groep_ids, is_laatste_pb=is_laatste_pb)

        rol_in = request.form.get('rol')
        if is_pb:
            effective_rol = 'beheerder'
        elif groep_ids:
            gekozen_groepen = Group.query.filter(Group.organisatie_id == org_id, Group.id.in_(groep_ids)).all()
            if any(g.get_permission('gebruikers') == 'schrijven' or g.naam.lower() in ('beheerders', 'beheerder') for g in gekozen_groepen):
                effective_rol = 'beheerder'
            elif all(not any(p.toegangsniveau == 'schrijven' for p in g.permissies) for g in gekozen_groepen):
                effective_rol = 'lezer'
            else:
                effective_rol = 'medewerker'
        elif rol_in:
            effective_rol = 'beheerder' if rol_in == 'platformbeheerder' else rol_in
        else:
            effective_rol = membership.rol

        if current_user.rol == 'platformbeheerder':
            user_global_rol = 'platformbeheerder' if is_pb else effective_rol
        else:
            user_global_rol = user.rol if user.rol == 'platformbeheerder' else effective_rol

        # Controleer unieke naam
        if naam_in != user.naam:
            bestaande_naam = User.query.filter(db.func.lower(User.naam) == naam_in.lower(), User.id != user.id).first()
            if bestaande_naam:
                flash(f'Gebruikersnaam {naam_in} is al in gebruik.', 'danger')
                return render_template('admin/user_form.html', actie='Wijzigen', user=user, membership=membership, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen, geselecteerde_groep_ids=geselecteerde_groep_ids, is_laatste_pb=is_laatste_pb)

        # Controleer unieke email
        if email_in and email_in != user.email:
            bestaande_email = User.query.filter(db.func.lower(User.email) == email_in, User.id != user.id).first()
            if bestaande_email:
                flash(f'Het e-mailadres {email_in} is al in gebruik door {bestaande_email.naam}.', 'danger')
                return render_template('admin/user_form.html', actie='Wijzigen', user=user, membership=membership, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen, geselecteerde_groep_ids=geselecteerde_groep_ids, is_laatste_pb=is_laatste_pb)

        user.naam = naam_in
        user.email = email_in
        user.telefoonnummer = telefoonnummer_in
        user.rol = user_global_rol
        membership.rol = effective_rol
        
        # Functies bijwerken voor deze organisatie
        user.functies = [f for f in user.functies if f.organisatie_id != org_id]
        if functie_ids:
            gekozen = Functie.query.filter(Functie.organisatie_id == org_id, Functie.id.in_(functie_ids)).all()
            user.functies.extend(gekozen)

        # Groepen bijwerken voor deze organisatie
        for ug in UserGroup.query.join(Group, UserGroup.groep_id == Group.id).filter(UserGroup.user_id == user.id, Group.organisatie_id == org_id).all():
            db.session.delete(ug)
        db.session.flush()

        if groep_ids:
            gekozen_groepen = Group.query.filter(Group.organisatie_id == org_id, Group.id.in_(groep_ids)).all()
            for grp in gekozen_groepen:
                db.session.add(UserGroup(user_id=user.id, groep_id=grp.id, toegekend_door_id=current_user.id))

        if user.id != 1:
            membership.actief = request.form.get('actief') == 'on'
            
        nieuw_ww = request.form.get('wachtwoord', '').strip()
        if nieuw_ww:
            user.wachtwoord_hash = generate_password_hash(nieuw_ww)
            user.moet_wachtwoord_wijzigen = True
        else:
            user.moet_wachtwoord_wijzigen = request.form.get('moet_wachtwoord_wijzigen') == 'on'
            
        try:
            db.session.commit()
            flash(f'Gebruiker {user.naam} bijgewerkt.', 'success')
            return redirect(url_for('admin.gebruikers'))
        except Exception as e:
            db.session.rollback()
            flash(f'Fout bij opslaan van gebruiker: {str(e)}', 'danger')
            return render_template('admin/user_form.html', actie='Wijzigen', user=user, membership=membership, form_data=request.form, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen, geselecteerde_groep_ids=geselecteerde_groep_ids, is_laatste_pb=is_laatste_pb)

    return render_template('admin/user_form.html', actie='Wijzigen', user=user, membership=membership, beschikbare_functies=beschikbare_functies, beschikbare_groepen=beschikbare_groepen, geselecteerde_groep_ids=geselecteerde_groep_ids, is_laatste_pb=is_laatste_pb)


# ─── Groepen & Permissies ───────────────────────────────────────────────────

@admin_bp.route('/groepen')
@login_required
@admin_required
def groepen_overzicht():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    groepen = Group.query.filter_by(organisatie_id=org_id).order_by(Group.naam.asc()).all()
    if not groepen:
        seed_standaard_groepen_voor_organisatie(org_id)
        groepen = Group.query.filter_by(organisatie_id=org_id).order_by(Group.naam.asc()).all()

    return render_template(
        'admin/groepen/index.html',
        groepen=groepen,
        ALL_FEATURES=ALL_FEATURES,
        FEATURE_LABELS=FEATURE_LABELS,
        org_id=org_id
    )


@admin_bp.route('/groepen/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def groep_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        beschrijving = request.form.get('beschrijving', '').strip() or None

        if not naam:
            flash('Groepsnaam is verplicht.', 'danger')
            return render_template('admin/groepen/form.html', actie='Nieuwe', groep=None, form_data=request.form, ALL_FEATURES=ALL_FEATURES, FEATURE_LABELS=FEATURE_LABELS, FEATURE_DESCRIPTIONS=FEATURE_DESCRIPTIONS, ACCESS_NONE=ACCESS_NONE, ACCESS_READ=ACCESS_READ, ACCESS_WRITE=ACCESS_WRITE)

        bestaande = Group.query.filter(
            db.func.lower(Group.naam) == naam.lower(),
            Group.organisatie_id == org_id
        ).first()
        if bestaande:
            flash(f'Er bestaat binnen deze organisatie al een groep met de naam "{naam}".', 'danger')
            return render_template('admin/groepen/form.html', actie='Nieuwe', groep=None, form_data=request.form, ALL_FEATURES=ALL_FEATURES, FEATURE_LABELS=FEATURE_LABELS, FEATURE_DESCRIPTIONS=FEATURE_DESCRIPTIONS, ACCESS_NONE=ACCESS_NONE, ACCESS_READ=ACCESS_READ, ACCESS_WRITE=ACCESS_WRITE)

        alleen_eigen_registraties = request.form.get('alleen_eigen_registraties') == 'on'

        nieuwe_groep = Group(
            organisatie_id=org_id,
            naam=naam,
            beschrijving=beschrijving,
            is_standaard=False,
            alleen_eigen_registraties=alleen_eigen_registraties,
            actief=True
        )
        db.session.add(nieuwe_groep)
        db.session.flush()

        for feat in ALL_FEATURES:
            level = request.form.get(f'perm_{feat}', ACCESS_NONE)
            if level not in ACCESS_LEVELS:
                level = ACCESS_NONE
            db.session.add(GroupPermission(groep_id=nieuwe_groep.id, functionaliteit=feat, toegangsniveau=level))

        db.session.commit()
        flash(f'Groep "{naam}" is succesvol aangemaakt.', 'success')
        return redirect(url_for('admin.groepen_overzicht'))

    return render_template('admin/groepen/form.html', actie='Nieuwe', groep=None, ALL_FEATURES=ALL_FEATURES, FEATURE_LABELS=FEATURE_LABELS, FEATURE_DESCRIPTIONS=FEATURE_DESCRIPTIONS, ACCESS_NONE=ACCESS_NONE, ACCESS_READ=ACCESS_READ, ACCESS_WRITE=ACCESS_WRITE)


@admin_bp.route('/groepen/<int:groep_id>/bewerken', methods=['GET', 'POST'])
@login_required
@admin_required
def groep_bewerken(groep_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    groep = Group.query.filter_by(id=groep_id, organisatie_id=org_id).first_or_404()
    is_platform_grp = groep.naam.lower() in ('platformbeheerders', 'platformbeheerder')

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        beschrijving = request.form.get('beschrijving', '').strip() or None
        actief = request.form.get('actief') == 'on' if 'actief' in request.form else True
        alleen_eigen_registraties = request.form.get('alleen_eigen_registraties') == 'on'

        if not naam:
            flash('Groepsnaam mag niet leeg zijn.', 'danger')
            return render_template('admin/groepen/form.html', actie='Bewerken', groep=groep, form_data=request.form, ALL_FEATURES=ALL_FEATURES, FEATURE_LABELS=FEATURE_LABELS, FEATURE_DESCRIPTIONS=FEATURE_DESCRIPTIONS, ACCESS_NONE=ACCESS_NONE, ACCESS_READ=ACCESS_READ, ACCESS_WRITE=ACCESS_WRITE, is_platform_grp=is_platform_grp)

        if not is_platform_grp and naam.lower() != groep.naam.lower():
            bestaande = Group.query.filter(
                db.func.lower(Group.naam) == naam.lower(),
                Group.organisatie_id == org_id,
                Group.id != groep.id
            ).first()
            if bestaande:
                flash(f'Er bestaat binnen deze organisatie al een groep met de naam "{naam}".', 'danger')
                return render_template('admin/groepen/form.html', actie='Bewerken', groep=groep, form_data=request.form, ALL_FEATURES=ALL_FEATURES, FEATURE_LABELS=FEATURE_LABELS, FEATURE_DESCRIPTIONS=FEATURE_DESCRIPTIONS, ACCESS_NONE=ACCESS_NONE, ACCESS_READ=ACCESS_READ, ACCESS_WRITE=ACCESS_WRITE, is_platform_grp=is_platform_grp)

        if is_platform_grp:
            groep.actief = True
            groep.alleen_eigen_registraties = False
            groep.beschrijving = beschrijving
        else:
            groep.naam = naam
            groep.beschrijving = beschrijving
            groep.actief = actief
            groep.alleen_eigen_registraties = alleen_eigen_registraties

        # Update permissies
        for feat in ALL_FEATURES:
            if is_platform_grp:
                level = ACCESS_WRITE
            else:
                level = request.form.get(f'perm_{feat}', ACCESS_NONE)
                if level not in ACCESS_LEVELS:
                    level = ACCESS_NONE
            perm = GroupPermission.query.filter_by(groep_id=groep.id, functionaliteit=feat).first()
            if not perm:
                db.session.add(GroupPermission(groep_id=groep.id, functionaliteit=feat, toegangsniveau=level))
            else:
                perm.toegangsniveau = level

        db.session.commit()
        flash(f'Groep "{groep.naam}" is succesvol bijgewerkt.', 'success')
        return redirect(url_for('admin.groepen_overzicht'))

    return render_template('admin/groepen/form.html', actie='Bewerken', groep=groep, ALL_FEATURES=ALL_FEATURES, FEATURE_LABELS=FEATURE_LABELS, FEATURE_DESCRIPTIONS=FEATURE_DESCRIPTIONS, ACCESS_NONE=ACCESS_NONE, ACCESS_READ=ACCESS_READ, ACCESS_WRITE=ACCESS_WRITE, is_platform_grp=is_platform_grp)


@admin_bp.route('/groepen/<int:groep_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def groep_verwijderen(groep_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    groep = Group.query.filter_by(id=groep_id, organisatie_id=org_id).first_or_404()

    if groep.is_standaard or groep.naam.lower() in ('platformbeheerders', 'platformbeheerder'):
        flash(f'Standaardgroep "{groep.naam}" kan niet verwijderd worden.', 'danger')
        return redirect(url_for('admin.groepen_overzicht'))

    naam = groep.naam
    db.session.delete(groep)
    db.session.commit()
    flash(f'Groep "{naam}" is verwijderd.', 'success')
    return redirect(url_for('admin.groepen_overzicht'))


@admin_bp.route('/groepen/<int:groep_id>/toggle', methods=['GET', 'POST'])
@login_required
@admin_required
def groep_toggle(groep_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    groep = Group.query.filter_by(id=groep_id, organisatie_id=org_id).first_or_404()

    if groep.naam.lower() in ('platformbeheerders', 'platformbeheerder'):
        flash('De groep "Platformbeheerders" kan niet worden gedeactiveerd om te voorkomen dat platformbeheerders zichzelf buitensluiten.', 'warning')
        return redirect(url_for('admin.groepen_overzicht'))

    groep.actief = not groep.actief
    db.session.commit()
    status_msg = 'geactiveerd' if groep.actief else 'gedeactiveerd'
    flash(f'Groep "{groep.naam}" is {status_msg}.', 'info')
    return redirect(url_for('admin.groepen_overzicht'))



@admin_bp.route('/gebruikers/<int:user_id>/toggle')
@login_required
@admin_required
def gebruiker_toggle(user_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie
    org_id = get_huidige_organisatie_id()
    
    user = db.get_or_404(User, user_id)
    if user.id == 1:
        flash('De eerste beheerder kan niet worden gedeactiveerd.', 'warning')
        return redirect(url_for('admin.gebruikers'))
        
    membership = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first_or_404()
    membership.actief = not membership.actief
    db.session.commit()
    status = 'geactiveerd' if membership.actief else 'gedeactiveerd'
    flash(f'Gebruiker {user.naam} {status}.', 'info')
    return redirect(url_for('admin.gebruikers'))


@admin_bp.route('/gebruikers/<int:user_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def gebruiker_verwijderen(user_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie
    from models.registration import Registration
    org_id = get_huidige_organisatie_id()

    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash('U kunt uw eigen account niet verwijderen.', 'danger')
        return redirect(url_for('admin.gebruikers'))

    if user.id == 1:
        flash('De hoofdbeheerder kan niet worden verwijderd.', 'danger')
        return redirect(url_for('admin.gebruikers'))

    if user.rol == 'platformbeheerder':
        active_pb_count = User.query.filter(User.rol == 'platformbeheerder', User.actief == True).count()
        if active_pb_count <= 1:
            flash('De laatste actieve platformbeheerder kan niet worden verwijderd om te voorkomen dat het platform onbeheerd raakt.', 'danger')
            return redirect(url_for('admin.gebruikers'))

    # GDPR-01: Controleer of de gebruiker behoort tot de huidige organisatie
    membership = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first_or_404()

    # Controleer of er een Digidokter gekoppeld is aan dit gebruikersaccount
    dd_count = Digidokter.query.filter_by(user_id=user.id).count()
    if dd_count > 0:
        flash(f'Gebruiker {user.naam} ({user.email}) kan niet worden verwijderd omdat er nog een Digidokter aan dit account is gekoppeld. Verwijder of ontkoppel eerst de Digidokter.', 'danger')
        return redirect(url_for('admin.gebruikers'))

    naam = user.naam

    # Indien de gebruiker ook actief is in andere organisaties: verbreek uitsluitend de koppeling met deze organisatie
    other_links_count = UserOrganisatie.query.filter(
        UserOrganisatie.user_id == user.id,
        UserOrganisatie.organisatie_id != org_id
    ).count()

    if other_links_count > 0:
        db.session.delete(membership)
        db.session.commit()
        flash(f'Gebruiker {naam} is ontkoppeld van deze organisatie. Het gebruikersaccount blijft behouden voor andere organisaties.', 'info')
        return redirect(url_for('admin.gebruikers'))

    # Gebruiker is exclusief aan deze organisatie gekoppeld: voer volledige gegevenswissing uit (Recht op vergetelheid)
    # 1. Re-attribueer mappen en documenten naar de uitvoerende beheerder zodat organisatie-kennis bewaard blijft
    from models.document import Folder, Document
    Folder.query.filter_by(aangemaakt_door_id=user.id).update({'aangemaakt_door_id': current_user.id})
    Document.query.filter_by(aangemaakt_door_id=user.id).update({'aangemaakt_door_id': current_user.id})
    Document.query.filter_by(gewijzigd_door_id=user.id).update({'gewijzigd_door_id': current_user.id})

    # 2. Anonimiseer evaluatieresponses
    from models.evaluation import EvaluationResponse
    EvaluationResponse.query.filter_by(user_id=user.id).update({'user_id': None})

    # 3. Anonimiseer registratie auteur veld
    Registration.query.filter_by(aangemaakt_door_id=user.id).update({'aangemaakt_door_id': None})

    # 4. Opschonen van feedback items, stemmen en reacties van deze gebruiker
    from models.feedback import FeedbackItem, FeedbackVote, FeedbackComment
    FeedbackVote.query.filter_by(user_id=user.id).delete()
    FeedbackComment.query.filter_by(user_id=user.id).delete()
    fb_user_items = FeedbackItem.query.filter_by(user_id=user.id).all()
    if fb_user_items:
        fb_ids = [f.id for f in fb_user_items]
        FeedbackVote.query.filter(FeedbackVote.feedback_id.in_(fb_ids)).delete(synchronize_session=False)
        FeedbackComment.query.filter(FeedbackComment.feedback_id.in_(fb_ids)).delete(synchronize_session=False)
        FeedbackItem.query.filter(FeedbackItem.id.in_(fb_ids)).delete(synchronize_session=False)
    FeedbackItem.query.filter_by(afgesloten_door_id=user.id).update({'afgesloten_door_id': None})

    # 5. Verwijder lidmaatschap en gebruiker
    db.session.delete(membership)
    db.session.delete(user)
    db.session.commit()

    flash(f'Gebruiker {naam} is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.gebruikers'))


# ─── Generieke beheer helper ─────────────────────────────────────────────────

def _beheer_lijst(model, template, naam_veld='naam'):
    from utils.tenant import filter_op_organisatie, get_huidige_organisatie_id
    from utils.stamgegevens import get_usage_counts
    org_id = get_huidige_organisatie_id()
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'

    query = filter_op_organisatie(model.query, model)
    if status_filter == 'actief':
        query = query.filter(model.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(model.actief == False)

    items = query.order_by(getattr(model, 'volgorde'), getattr(model, naam_veld)).all()
    usage_counts = get_usage_counts(model, org_id)
    return render_template(template, items=items, usage_counts=usage_counts, status_filter=status_filter)


def _beheer_toggle(model, item_id, redirect_endpoint):
    from utils.tenant import get_huidige_organisatie_id
    from utils.stamgegevens import toggle_stamgegeven_status
    org_id = get_huidige_organisatie_id()
    naam, actief = toggle_stamgegeven_status(model, item_id, org_id)
    status_msg = 'geactiveerd' if actief else 'gedeactiveerd'
    flash(f'{naam} {status_msg}.', 'info')
    status_param = request.args.get('status')
    if status_param and status_param in ('actief', 'inactief', 'alle'):
        return redirect(url_for(redirect_endpoint, status=status_param))
    return redirect(url_for(redirect_endpoint))


def _beheer_volgorde(model, item_id, richting, redirect_endpoint):
    """Verplaats een item omhoog of omlaag in de volgorde."""
    from utils.tenant import get_huidige_organisatie_id
    from utils.stamgegevens import wijzig_stamgegeven_volgorde
    org_id = get_huidige_organisatie_id()
    wijzig_stamgegeven_volgorde(model, item_id, richting, org_id)
    status_param = request.args.get('status')
    if status_param and status_param in ('actief', 'inactief', 'alle'):
        return redirect(url_for(redirect_endpoint, status=status_param))
    return redirect(url_for(redirect_endpoint))


# ─── Digidokters ─────────────────────────────────────────────────────────────

@admin_bp.route('/digidokters')
@login_required
@admin_required
def digidokters():
    return _beheer_lijst(Digidokter, 'admin/digidokters.html')


@admin_bp.route('/digidokters/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def digidokter_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie
    from models.user import User
    org_id = get_huidige_organisatie_id()

    org_users = UserOrganisatie.query.filter_by(organisatie_id=org_id).all()
    beschikbare_gebruikers = [uo.user for uo in org_users if uo.user]

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        actief = request.form.get('actief') == 'on'

        if not email:
            flash('E-mailadres is verplicht.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Nieuw', item=None, gebruikers=beschikbare_gebruikers, form_data=request.form)

        user = User.query.filter(db.func.lower(User.email) == email).first()
        if not user:
            flash(f'Er bestaat geen gebruiker met e-mailadres "{email}". Maak deze gebruiker eerst aan in Gebruikersbeheer.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Nieuw', item=None, gebruikers=beschikbare_gebruikers, form_data=request.form)

        uo = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first()
        if not uo:
            flash(f'Gebruiker {user.naam} ({user.email}) is nog niet gekoppeld aan deze organisatie.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Nieuw', item=None, gebruikers=beschikbare_gebruikers, form_data=request.form)

        naam_invoer = request.form.get('naam', '').strip()
        naam = naam_invoer if naam_invoer else user.naam

        bestaande_dd = Digidokter.query.filter(
            Digidokter.organisatie_id == org_id,
            db.or_(
                Digidokter.user_id == user.id,
                db.func.lower(Digidokter.naam) == db.func.lower(naam)
            )
        ).first()
        if bestaande_dd:
            flash(f'Er bestaat in deze organisatie al een Digidokter genaamd "{naam}" of gekoppeld aan e-mailadres {user.email}.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Nieuw', item=None, gebruikers=beschikbare_gebruikers, form_data=request.form)

        max_volgorde = db.session.query(db.func.max(Digidokter.volgorde)).filter(Digidokter.organisatie_id == org_id).scalar() or 0
        dd = Digidokter(
            naam=naam,
            user_id=user.id,
            volgorde=max_volgorde + 1,
            organisatie_id=org_id,
            actief=actief
        )
        db.session.add(dd)
        db.session.commit()
        flash(f'Digidokter {naam} ({user.email}) succesvol toegevoegd.', 'success')
        return redirect(url_for('admin.digidokters'))

    return render_template('admin/digidokter_form.html', actie='Nieuw', item=None, gebruikers=beschikbare_gebruikers)


@admin_bp.route('/digidokters/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def digidokter_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import UserOrganisatie
    from models.user import User
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Digidokter, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    org_users = UserOrganisatie.query.filter_by(organisatie_id=org_id).all()
    beschikbare_gebruikers = [uo.user for uo in org_users if uo.user]
        
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        actief = request.form.get('actief') == 'on'
        naam_invoer = request.form.get('naam', '').strip()
        doel_naam = naam_invoer if naam_invoer else item.naam

        if not email:
            flash('E-mailadres is verplicht.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Wijzigen', item=item, gebruikers=beschikbare_gebruikers, form_data=request.form)

        user = User.query.filter(db.func.lower(User.email) == email).first()
        if not user:
            flash(f'Er bestaat geen gebruiker met e-mailadres "{email}". Maak deze gebruiker eerst aan in Gebruikersbeheer.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Wijzigen', item=item, gebruikers=beschikbare_gebruikers, form_data=request.form)

        uo = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first()
        if not uo:
            flash(f'Gebruiker {user.naam} ({user.email}) is niet gekoppeld aan deze organisatie.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Wijzigen', item=item, gebruikers=beschikbare_gebruikers, form_data=request.form)

        bestaande_dd = Digidokter.query.filter(
            Digidokter.organisatie_id == org_id,
            Digidokter.id != item.id,
            db.or_(
                Digidokter.user_id == user.id,
                db.func.lower(Digidokter.naam) == db.func.lower(doel_naam)
            )
        ).first()
        if bestaande_dd:
            flash(f'Er bestaat in deze organisatie al een andere Digidokter genaamd "{doel_naam}" of gekoppeld aan e-mailadres {user.email}.', 'danger')
            return render_template('admin/digidokter_form.html', actie='Wijzigen', item=item, gebruikers=beschikbare_gebruikers, form_data=request.form)

        item.user_id = user.id
        item.naam = doel_naam
        item.actief = actief
        db.session.commit()
        flash(f'Digidokter {item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.digidokters'))

    return render_template('admin/digidokter_form.html', actie='Wijzigen', item=item, gebruikers=beschikbare_gebruikers)


@admin_bp.route('/digidokters/<int:item_id>/toggle')
@login_required
@admin_required
def digidokter_toggle(item_id):
    return _beheer_toggle(Digidokter, item_id, 'admin.digidokters')


@admin_bp.route('/digidokters/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def digidokter_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    dd = db.get_or_404(Digidokter, item_id)

    if dd.organisatie_id != org_id:
        from flask import abort
        abort(403)

    if len(dd.registraties) > 0:
        flash(f'Digidokter {dd.naam} kan niet worden verwijderd omdat er nog {len(dd.registraties)} registratie(s) op zijn/haar naam staan. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.digidokters'))

    naam = dd.naam
    db.session.delete(dd)
    db.session.commit()
    flash(f'Digidokter {naam} is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.digidokters'))


@admin_bp.route('/digidokters/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def digidokter_volgorde(item_id, richting):
    return _beheer_volgorde(Digidokter, item_id, richting, 'admin.digidokters')


# ─── Leeftijdscategorieën ────────────────────────────────────────────────────

@admin_bp.route('/leeftijdscategorieën')
@login_required
@admin_required
def leeftijdscategorieën():
    return _beheer_lijst(AgeCategory, 'admin/age_categories.html')


@admin_bp.route('/leeftijdscategorieën/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def leeftijdscategorie_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    actieve_items = AgeCategory.query.filter_by(organisatie_id=org_id, actief=True).order_by(AgeCategory.volgorde, AgeCategory.naam).all()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Leeftijdscategorie', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.leeftijdscategorieën'),
                                   actieve_items=actieve_items, toon_mapping=True)
        max_volgorde = db.session.query(db.func.max(AgeCategory.volgorde)).filter(AgeCategory.organisatie_id == org_id).scalar() or 0
        is_actief = request.form.get('actief') == 'on' if 'actief' in request.form else True
        mapped_to_id = request.form.get('mapped_to_id', type=int) or None if not is_actief else None
        if mapped_to_id:
            target = db.session.get(AgeCategory, mapped_to_id)
            if not target or target.organisatie_id != org_id or not target.actief:
                mapped_to_id = None
        db.session.add(AgeCategory(naam=naam, volgorde=max_volgorde + 1, organisatie_id=org_id,
                                   actief=is_actief, mapped_to_id=mapped_to_id))
        db.session.commit()
        flash(f'Leeftijdscategorie {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.leeftijdscategorieën'))
    return render_template('admin/item_form.html', titel='Leeftijdscategorie', actie='Nieuw',
                           item=None, terug_url=url_for('admin.leeftijdscategorieën'),
                           actieve_items=actieve_items, toon_mapping=True)


@admin_bp.route('/leeftijdscategorieën/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def leeftijdscategorie_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(AgeCategory, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    actieve_items = AgeCategory.query.filter_by(organisatie_id=org_id, actief=True).filter(AgeCategory.id != item_id).order_by(AgeCategory.volgorde, AgeCategory.naam).all()

    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        if item.actief:
            item.mapped_to_id = None
        else:
            mapped_to_id = request.form.get('mapped_to_id', type=int) or None
            if mapped_to_id and mapped_to_id != item.id:
                target = db.session.get(AgeCategory, mapped_to_id)
                if target and target.organisatie_id == org_id and target.actief:
                    item.mapped_to_id = mapped_to_id
                else:
                    item.mapped_to_id = None
            else:
                item.mapped_to_id = None
        db.session.commit()
        flash(f'{item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.leeftijdscategorieën'))
    return render_template('admin/item_form.html', titel='Leeftijdscategorie', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.leeftijdscategorieën'),
                           actieve_items=actieve_items, toon_mapping=True)


@admin_bp.route('/leeftijdscategorieën/<int:item_id>/toggle')
@login_required
@admin_required
def leeftijdscategorie_toggle(item_id):
    return _beheer_toggle(AgeCategory, item_id, 'admin.leeftijdscategorieën')


@admin_bp.route('/leeftijdscategorieën/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def leeftijdscategorie_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.registration import Registration
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(AgeCategory, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    count = Registration.query.filter_by(leeftijdscategorie_id=item.id).count()
    dn_count = Deelnemer.query.filter_by(leeftijdscategorie_id=item.id).count()
    if count > 0 or dn_count > 0:
        details = []
        if count > 0:
            details.append(f"{count} registratie(s)")
        if dn_count > 0:
            details.append(f"{dn_count} deelnemer(s)")
        flash(f'Leeftijdscategorie "{item.naam}" kan niet worden verwijderd omdat er nog {" en ".join(details)} aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.leeftijdscategorieën'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Leeftijdscategorie "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.leeftijdscategorieën'))


@admin_bp.route('/leeftijdscategorieën/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def leeftijdscategorie_volgorde(item_id, richting):
    return _beheer_volgorde(AgeCategory, item_id, richting, 'admin.leeftijdscategorieën')


# ─── Toestellen ──────────────────────────────────────────────────────────────

@admin_bp.route('/toestellen')
@login_required
@admin_required
def toestellen():
    return _beheer_lijst(Device, 'admin/devices.html')


@admin_bp.route('/toestellen/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def toestel_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    actieve_items = Device.query.filter_by(organisatie_id=org_id, actief=True).order_by(Device.volgorde, Device.naam).all()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Toestel', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.toestellen'),
                                   actieve_items=actieve_items, toon_mapping=True)
        max_volgorde = db.session.query(db.func.max(Device.volgorde)).filter(Device.organisatie_id == org_id).scalar() or 0
        is_actief = request.form.get('actief') == 'on' if 'actief' in request.form else True
        mapped_to_id = request.form.get('mapped_to_id', type=int) or None if not is_actief else None
        if mapped_to_id:
            target = db.session.get(Device, mapped_to_id)
            if not target or target.organisatie_id != org_id or not target.actief:
                mapped_to_id = None
        db.session.add(Device(naam=naam, volgorde=max_volgorde + 1, organisatie_id=org_id,
                              actief=is_actief, mapped_to_id=mapped_to_id))
        db.session.commit()
        flash(f'Toestel {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.toestellen'))
    return render_template('admin/item_form.html', titel='Toestel', actie='Nieuw',
                           item=None, terug_url=url_for('admin.toestellen'),
                           actieve_items=actieve_items, toon_mapping=True)


@admin_bp.route('/toestellen/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def toestel_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Device, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    actieve_items = Device.query.filter_by(organisatie_id=org_id, actief=True).filter(Device.id != item_id).order_by(Device.volgorde, Device.naam).all()

    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        if item.actief:
            item.mapped_to_id = None
        else:
            mapped_to_id = request.form.get('mapped_to_id', type=int) or None
            if mapped_to_id and mapped_to_id != item.id:
                target = db.session.get(Device, mapped_to_id)
                if target and target.organisatie_id == org_id and target.actief:
                    item.mapped_to_id = mapped_to_id
                else:
                    item.mapped_to_id = None
            else:
                item.mapped_to_id = None
        db.session.commit()
        flash(f'{item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.toestellen'))
    return render_template('admin/item_form.html', titel='Toestel', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.toestellen'),
                           actieve_items=actieve_items, toon_mapping=True)



@admin_bp.route('/toestellen/<int:item_id>/toggle')
@login_required
@admin_required
def toestel_toggle(item_id):
    return _beheer_toggle(Device, item_id, 'admin.toestellen')


@admin_bp.route('/toestellen/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def toestel_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.registration import Registration
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Device, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    count = Registration.query.filter_by(toestel_id=item.id).count()
    dn_count = Deelnemer.query.filter_by(toestel_id=item.id).count()
    if count > 0 or dn_count > 0:
        details = []
        if count > 0:
            details.append(f"{count} registratie(s)")
        if dn_count > 0:
            details.append(f"{dn_count} deelnemer(s)")
        flash(f'Toestel "{item.naam}" kan niet worden verwijderd omdat er nog {" en ".join(details)} aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.toestellen'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Toestel "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.toestellen'))


@admin_bp.route('/toestellen/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def toestel_volgorde(item_id, richting):
    return _beheer_volgorde(Device, item_id, richting, 'admin.toestellen')


# ─── Herkomsten ──────────────────────────────────────────────────────────────

@admin_bp.route('/herkomsten')
@login_required
@admin_required
def herkomsten():
    return _beheer_lijst(Herkomst, 'admin/herkomsten.html')


@admin_bp.route('/herkomsten/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def herkomst_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Herkomst', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.herkomsten'))
        max_volgorde = db.session.query(db.func.max(Herkomst.volgorde)).filter(Herkomst.organisatie_id == org_id).scalar() or 0
        db.session.add(Herkomst(naam=naam, volgorde=max_volgorde + 1, organisatie_id=org_id,
                               actief=request.form.get('actief') == 'on' if 'actief' in request.form else True))
        db.session.commit()
        flash(f'Herkomst {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.herkomsten'))
    return render_template('admin/item_form.html', titel='Herkomst', actie='Nieuw',
                           item=None, terug_url=url_for('admin.herkomsten'))


@admin_bp.route('/herkomsten/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def herkomst_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Herkomst, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        db.session.commit()
        flash(f'{item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.herkomsten'))
    return render_template('admin/item_form.html', titel='Herkomst', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.herkomsten'))


@admin_bp.route('/herkomsten/<int:item_id>/toggle')
@login_required
@admin_required
def herkomst_toggle(item_id):
    return _beheer_toggle(Herkomst, item_id, 'admin.herkomsten')


@admin_bp.route('/herkomsten/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def herkomst_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.registration import Registration
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Herkomst, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    count = Registration.query.filter_by(herkomst_id=item.id).count()
    if count > 0:
        flash(f'Herkomst "{item.naam}" kan niet worden verwijderd omdat er nog {count} registratie(s) aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.herkomsten'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Herkomst "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.herkomsten'))


@admin_bp.route('/herkomsten/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def herkomst_volgorde(item_id, richting):
    return _beheer_volgorde(Herkomst, item_id, richting, 'admin.herkomsten')


# ─── Genderidentiteiten ──────────────────────────────────────────────────────

@admin_bp.route('/genderidentiteiten')
@login_required
@admin_required
def genderidentiteiten():
    return _beheer_lijst(GenderIdentity, 'admin/genderidentiteiten.html')


@admin_bp.route('/genderidentiteiten/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def genderidentiteit_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        if not naam:
            flash('Omschrijving / naam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Genderidentiteit', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.genderidentiteiten'))
        max_volgorde = db.session.query(db.func.max(GenderIdentity.volgorde)).filter(GenderIdentity.organisatie_id == org_id).scalar() or 0
        db.session.add(GenderIdentity(naam=naam, volgorde=max_volgorde + 1, organisatie_id=org_id,
                                     actief=request.form.get('actief') == 'on' if 'actief' in request.form else True))
        db.session.commit()
        flash(f'Genderidentiteit {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.genderidentiteiten'))
    return render_template('admin/item_form.html', titel='Genderidentiteit', actie='Nieuw',
                           item=None, terug_url=url_for('admin.genderidentiteiten'))


@admin_bp.route('/genderidentiteiten/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def genderidentiteit_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(GenderIdentity, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        db.session.commit()
        flash(f'Genderidentiteit {item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.genderidentiteiten'))
    return render_template('admin/item_form.html', titel='Genderidentiteit', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.genderidentiteiten'))


@admin_bp.route('/genderidentiteiten/<int:item_id>/toggle')
@login_required
@admin_required
def genderidentiteit_toggle(item_id):
    return _beheer_toggle(GenderIdentity, item_id, 'admin.genderidentiteiten')


@admin_bp.route('/genderidentiteiten/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def genderidentiteit_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(GenderIdentity, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    count = (
        Registration.query
        .filter(Registration.organisatie_id == org_id)
        .filter(Registration.gender_identity_id == item.id)
        .count()
    )
    if count > 0:
        flash(f'Genderidentiteit "{item.naam}" kan niet worden verwijderd omdat er nog {count} registratie(s) aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.genderidentiteiten'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Genderidentiteit "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.genderidentiteiten'))


@admin_bp.route('/genderidentiteiten/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def genderidentiteit_volgorde(item_id, richting):
    return _beheer_volgorde(GenderIdentity, item_id, richting, 'admin.genderidentiteiten')


# ─── Functies ────────────────────────────────────────────────────────────────

@admin_bp.route('/functies')
@login_required
@admin_required
def functies():
    return _beheer_lijst(Functie, 'admin/functies.html')


@admin_bp.route('/functies/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def functie_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        if not naam:
            flash('Functienaam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Functie', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.functies'))
        max_volgorde = db.session.query(db.func.max(Functie.volgorde)).filter(Functie.organisatie_id == org_id).scalar() or 0
        db.session.add(Functie(naam=naam, volgorde=max_volgorde + 1, organisatie_id=org_id,
                               actief=request.form.get('actief') == 'on' if 'actief' in request.form else True))
        db.session.commit()
        flash(f'Functie {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.functies'))
    return render_template('admin/item_form.html', titel='Functie', actie='Nieuw',
                           item=None, terug_url=url_for('admin.functies'))


@admin_bp.route('/functies/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def functie_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Functie, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        db.session.commit()
        flash(f'Functie {item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.functies'))
    return render_template('admin/item_form.html', titel='Functie', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.functies'))


@admin_bp.route('/functies/<int:item_id>/toggle')
@login_required
@admin_required
def functie_toggle(item_id):
    return _beheer_toggle(Functie, item_id, 'admin.functies')


@admin_bp.route('/functies/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def functie_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Functie, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    count = db.session.query(user_functies).filter_by(functie_id=item.id).count()
    if count > 0:
        flash(f'Functie "{item.naam}" kan niet worden verwijderd omdat deze nog is toegekend aan {count} gebruiker(s). U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.functies'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Functie "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.functies'))


@admin_bp.route('/functies/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def functie_volgorde(item_id, richting):
    return _beheer_volgorde(Functie, item_id, richting, 'admin.functies')


# ─── Resultaten van het bezoek ───────────────────────────────────────────────

@admin_bp.route('/resultaten')
@login_required
@admin_required
def resultaten():
    return _beheer_lijst(Resultaat, 'admin/resultaten.html', naam_veld='omschrijving')


@admin_bp.route('/resultaten/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def resultaat_nieuw():
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()

    if request.method == 'POST':
        omschrijving = request.form.get('omschrijving', '').strip() or request.form.get('naam', '').strip()
        if not omschrijving:
            flash('Omschrijving is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Resultaat', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.resultaten'))
        existing = Resultaat.query.filter(
            db.func.lower(Resultaat.omschrijving) == omschrijving.lower(),
            Resultaat.organisatie_id == org_id
        ).first()
        if existing:
            flash(f'Resultaat "{omschrijving}" bestaat al.', 'danger')
            return render_template('admin/item_form.html', titel='Resultaat', actie='Nieuw',
                                   item=None, terug_url=url_for('admin.resultaten'))

        max_volgorde = db.session.query(db.func.max(Resultaat.volgorde)).filter(Resultaat.organisatie_id == org_id).scalar() or 0
        db.session.add(Resultaat(omschrijving=omschrijving, volgorde=max_volgorde + 1, organisatie_id=org_id,
                                 actief=request.form.get('actief') == 'on' if 'actief' in request.form else True))
        db.session.commit()
        flash(f'Resultaat "{omschrijving}" toegevoegd.', 'success')
        return redirect(url_for('admin.resultaten'))
    return render_template('admin/item_form.html', titel='Resultaat', actie='Nieuw',
                           item=None, terug_url=url_for('admin.resultaten'))


@admin_bp.route('/resultaten/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def resultaat_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Resultaat, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    if request.method == 'POST':
        omschrijving = request.form.get('omschrijving', request.form.get('naam', item.omschrijving)).strip()
        if not omschrijving:
            flash('Omschrijving is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Resultaat', actie='Wijzigen',
                                   item=item, terug_url=url_for('admin.resultaten'))
        existing = Resultaat.query.filter(
            db.func.lower(Resultaat.omschrijving) == omschrijving.lower(),
            Resultaat.organisatie_id == org_id,
            Resultaat.id != item_id
        ).first()
        if existing:
            flash(f'Resultaat "{omschrijving}" bestaat al.', 'danger')
            return render_template('admin/item_form.html', titel='Resultaat', actie='Wijzigen',
                                   item=item, terug_url=url_for('admin.resultaten'))

        item.omschrijving = omschrijving
        item.actief = request.form.get('actief') == 'on'
        db.session.commit()
        flash(f'Resultaat "{item.omschrijving}" bijgewerkt.', 'success')
        return redirect(url_for('admin.resultaten'))
    return render_template('admin/item_form.html', titel='Resultaat', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.resultaten'))


@admin_bp.route('/resultaten/<int:item_id>/toggle')
@login_required
@admin_required
def resultaat_toggle(item_id):
    return _beheer_toggle(Resultaat, item_id, 'admin.resultaten')


@admin_bp.route('/resultaten/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def resultaat_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id, filter_op_organisatie
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Resultaat, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    count = (
        filter_op_organisatie(Registration.query, Registration)
        .filter(Registration.resultaat_id == item.id)
        .count()
    )
    if count > 0:
        flash(f'Resultaat "{item.omschrijving}" kan niet worden verwijderd omdat er nog {count} registratie(s) aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.resultaten'))

    naam = item.omschrijving
    db.session.delete(item)
    db.session.commit()
    flash(f'Resultaat "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.resultaten'))


@admin_bp.route('/resultaten/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def resultaat_volgorde(item_id, richting):
    return _beheer_volgorde(Resultaat, item_id, richting, 'admin.resultaten')



@admin_bp.route('/backup')
@login_required
@admin_required
@limiter.limit("5 per minute; 20 per hour")
def backup():
    import json
    from datetime import datetime
    from flask import Response
    from models.organisatie import Organisatie
    from utils.tenant import get_huidige_organisatie_id
    from utils.backup_handler import maak_backup

    org_id = get_huidige_organisatie_id()
    org = db.session.get(Organisatie, org_id)

    backup_dict = maak_backup(org_id)
    json_bytes = json.dumps(backup_dict, indent=2, ensure_ascii=False).encode('utf-8')
    date_str = datetime.now().strftime('%Y%m%d_%H%M%S')
    org_slug = org.slug if org else 'organisatie'
    filename = f"backup_{org_slug}_{date_str}.json"

    return Response(
        json_bytes,
        mimetype="application/json",
        headers={"Content-disposition": f"attachment; filename={filename}"}
    )


@admin_bp.route('/restore', methods=['GET', 'POST'])
@login_required
@admin_required
@limiter.limit("5 per minute; 20 per hour")
def restore():
    from utils.tenant import get_huidige_organisatie_id
    from utils.backup_handler import herstel_backup

    org_id = get_huidige_organisatie_id()

    if request.method == 'POST':
        file = request.files.get('backup_file')
        if not file or file.filename == '':
            flash('Gelieve een geldig JSON-bestand te selecteren.', 'danger')
            return redirect(url_for('admin.restore'))

        success, msg = herstel_backup(org_id, file, current_user.id)
        if success:
            flash(msg, 'success')
            return redirect(url_for('admin.gebruikers'))
        else:
            flash(msg, 'danger')
            return redirect(url_for('admin.restore'))

    return render_template('admin/restore.html')


# ─── Activiteitstypes ───────────────────────────────────────────────────────

@admin_bp.route('/activiteitstypes')
@login_required
@admin_required
def activiteitstypes():
    from utils.tenant import filter_op_organisatie, get_huidige_organisatie_id
    from models.agenda import AgendaItem
    from models.evaluation import EvaluationForm, EvaluationResponse
    org_id = get_huidige_organisatie_id()
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'

    query = filter_op_organisatie(ActivityType.query, ActivityType)
    if status_filter == 'actief':
        query = query.filter(ActivityType.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(ActivityType.actief == False)

    items = query.order_by(ActivityType.volgorde, ActivityType.naam).all()

    agenda_counts = dict(
        db.session.query(AgendaItem.type_id, db.func.count(AgendaItem.id))
        .filter_by(organisatie_id=org_id)
        .group_by(AgendaItem.type_id)
        .all()
    )
    eval_counts = dict(
        db.session.query(EvaluationForm.activity_type_id, db.func.count(EvaluationResponse.id))
        .join(EvaluationResponse, EvaluationResponse.form_id == EvaluationForm.id)
        .filter(EvaluationForm.organisatie_id == org_id)
        .group_by(EvaluationForm.activity_type_id)
        .all()
    )
    return render_template('admin/activiteitstypes.html', items=items, agenda_counts=agenda_counts, eval_counts=eval_counts, status_filter=status_filter)


@admin_bp.route('/activiteitstypes/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def activiteitstype_nieuw():
    from utils.tenant import get_huidige_organisatie_id, set_organisatie_id_op_model
    org_id = get_huidige_organisatie_id()
    
    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Activiteitstype', actie='Toevoegen', item=None, terug_url=url_for('admin.activiteitstypes'))
            
        existing = ActivityType.query.filter_by(organisatie_id=org_id, naam=naam).first()
        if existing:
            flash('Dit activiteitstype bestaat al.', 'danger')
            return render_template('admin/item_form.html', titel='Activiteitstype', actie='Toevoegen', item=None, form_data=request.form, terug_url=url_for('admin.activiteitstypes'))
            
        max_volgorde = db.session.query(db.func.max(ActivityType.volgorde)).filter_by(organisatie_id=org_id).scalar() or 0
        actief = request.form.get('actief') == 'on' if 'actief' in request.form else True
        heeft_evaluatie = request.form.get('heeft_evaluatie') == 'on'
        registreer_deelnemers = request.form.get('registreer_deelnemers') == 'on'
        kleur = request.form.get('kleur', 'blue')
        item = ActivityType(naam=naam, actief=actief, heeft_evaluatie=heeft_evaluatie, registreer_deelnemers=registreer_deelnemers, kleur=kleur, volgorde=max_volgorde + 1)
        set_organisatie_id_op_model(item)
        db.session.add(item)
        db.session.commit()
        flash(f'Activiteitstype {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.activiteitstypes'))
        
    return render_template('admin/item_form.html', titel='Activiteitstype', actie='Toevoegen', item=None, terug_url=url_for('admin.activiteitstypes'))


@admin_bp.route('/activiteitstypes/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def activiteitstype_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(ActivityType, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        item.heeft_evaluatie = request.form.get('heeft_evaluatie') == 'on'
        item.registreer_deelnemers = request.form.get('registreer_deelnemers') == 'on'
        item.kleur = request.form.get('kleur', 'blue')
        db.session.commit()
        flash(f'{item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.activiteitstypes'))
    return render_template('admin/item_form.html', titel='Activiteitstype', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.activiteitstypes'))



@admin_bp.route('/activiteitstypes/<int:item_id>/toggle')
@login_required
@admin_required
def activiteitstype_toggle(item_id):
    return _beheer_toggle(ActivityType, item_id, 'admin.activiteitstypes')


@admin_bp.route('/activiteitstypes/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def activiteitstype_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.agenda import AgendaItem
    from models.evaluation import EvaluationForm, EvaluationResponse
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(ActivityType, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    agenda_count = AgendaItem.query.filter_by(type_id=item.id).count()
    if agenda_count > 0:
        flash(f'Activiteitstype "{item.naam}" kan niet worden verwijderd omdat er nog {agenda_count} agenda-activiteit(en) aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.activiteitstypes'))

    eval_form = EvaluationForm.query.filter_by(activity_type_id=item.id, organisatie_id=org_id).first()
    if eval_form:
        resp_count = EvaluationResponse.query.filter_by(form_id=eval_form.id).count()
        if resp_count > 0:
            flash(f'Activiteitstype "{item.naam}" kan niet worden verwijderd omdat er al {resp_count} ingevulde evaluatie(s) aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
            return redirect(url_for('admin.activiteitstypes'))
        # Als er een evaluatieformulier is zonder reacties: ruim het formulier en de vragen op
        db.session.delete(eval_form)
        db.session.flush()

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Activiteitstype "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.activiteitstypes'))


@admin_bp.route('/activiteitstypes/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def activiteitstype_volgorde(item_id, richting):
    return _beheer_volgorde(ActivityType, item_id, richting, 'admin.activiteitstypes')


# ─── Locaties ───────────────────────────────────────────────────────────────

@admin_bp.route('/locaties')
@login_required
@admin_required
def locaties():
    from utils.tenant import filter_op_organisatie, get_huidige_organisatie_id
    from models.agenda import AgendaItem
    org_id = get_huidige_organisatie_id()
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'

    query = filter_op_organisatie(Location.query, Location)
    if status_filter == 'actief':
        query = query.filter(Location.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(Location.actief == False)

    items = query.order_by(Location.volgorde, Location.naam).all()
    agenda_counts = dict(
        db.session.query(AgendaItem.locatie_id, db.func.count(AgendaItem.id))
        .filter_by(organisatie_id=org_id)
        .group_by(AgendaItem.locatie_id)
        .all()
    )
    reg_counts = dict(
        db.session.query(Registration.locatie_id, db.func.count(Registration.id))
        .filter_by(organisatie_id=org_id)
        .group_by(Registration.locatie_id)
        .all()
    )
    usage_counts = {}
    for lid in set(list(agenda_counts.keys()) + list(reg_counts.keys())):
        usage_counts[lid] = agenda_counts.get(lid, 0) + reg_counts.get(lid, 0)
    return render_template('admin/locaties.html', items=items, usage_counts=usage_counts, status_filter=status_filter)


@admin_bp.route('/locaties/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def locatie_nieuw():
    from utils.tenant import get_huidige_organisatie_id, set_organisatie_id_op_model
    org_id = get_huidige_organisatie_id()
    
    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        gebruikt_voor_consultaties = request.form.get('gebruikt_voor_consultaties') == 'on'
        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/item_form.html', titel='Locatie', actie='Toevoegen', item=None, terug_url=url_for('admin.locaties'))
            
        existing = Location.query.filter_by(organisatie_id=org_id, naam=naam).first()
        if existing:
            flash('Deze locatie bestaat al.', 'danger')
            return render_template('admin/item_form.html', titel='Locatie', actie='Toevoegen', item=None, form_data=request.form, terug_url=url_for('admin.locaties'))
            
        max_volgorde = db.session.query(db.func.max(Location.volgorde)).filter_by(organisatie_id=org_id).scalar() or 0
        item = Location(naam=naam, actief=True, volgorde=max_volgorde + 1, gebruikt_voor_consultaties=gebruikt_voor_consultaties)
        set_organisatie_id_op_model(item)
        db.session.add(item)
        db.session.commit()
        flash(f'Locatie {naam} toegevoegd.', 'success')
        return redirect(url_for('admin.locaties'))
        
    return render_template('admin/item_form.html', titel='Locatie', actie='Toevoegen', item=None, terug_url=url_for('admin.locaties'))


@admin_bp.route('/locaties/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def locatie_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Location, item_id)
    
    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)
        
    if request.method == 'POST':
        item.naam = request.form.get('naam', item.naam).strip()
        item.actief = request.form.get('actief') == 'on'
        item.gebruikt_voor_consultaties = request.form.get('gebruikt_voor_consultaties') == 'on'
        db.session.commit()
        flash(f'{item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.locaties'))
    return render_template('admin/item_form.html', titel='Locatie', actie='Wijzigen',
                           item=item, terug_url=url_for('admin.locaties'))


@admin_bp.route('/locaties/<int:item_id>/toggle')
@login_required
@admin_required
def locatie_toggle(item_id):
    return _beheer_toggle(Location, item_id, 'admin.locaties')


@admin_bp.route('/locaties/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def locatie_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.agenda import AgendaItem
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Location, item_id)

    if item.organisatie_id != org_id:
        from flask import abort
        abort(403)

    agenda_count = AgendaItem.query.filter_by(locatie_id=item.id).count()
    reg_count = Registration.query.filter_by(locatie_id=item.id).count()
    if agenda_count > 0 or reg_count > 0:
        redenen = []
        if reg_count > 0:
            redenen.append(f'{reg_count} consultatie-registratie(s)')
        if agenda_count > 0:
            redenen.append(f'{agenda_count} agenda-activiteit(en)')
        flash(f'Locatie "{item.naam}" kan niet worden verwijderd omdat er nog {" en ".join(redenen)} aan gekoppeld zijn. U kunt de status wel op gedeactiveerd zetten.', 'warning')
        return redirect(url_for('admin.locaties'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Locatie "{naam}" is succesvol verwijderd.', 'success')
    return redirect(url_for('admin.locaties'))


@admin_bp.route('/locaties/<int:item_id>/volgorde/<richting>')
@login_required
@admin_required
def locatie_volgorde(item_id, richting):
    return _beheer_volgorde(Location, item_id, richting, 'admin.locaties')


@admin_bp.route('/audit-log')
@login_required
@admin_required
def audit_log():
    from models.audit import AuditLog
    from models.organisatie import Organisatie
    from utils.tenant import get_huidige_organisatie_id
    from datetime import datetime, time
    
    org_id = get_huidige_organisatie_id()
    
    page = request.args.get('page', 1, type=int)
    sort_by = request.args.get('sort_by', 'timestamp').strip().lower()
    direction = request.args.get('direction', 'desc' if sort_by == 'timestamp' else 'asc').strip().lower()
    if direction not in ('asc', 'desc'):
        direction = 'desc' if sort_by == 'timestamp' else 'asc'

    valid_sort_columns = ('timestamp', 'gebruiker', 'operatie', 'tabel', 'record_id', 'organisatie')
    if sort_by not in valid_sort_columns:
        sort_by = 'timestamp'

    datum_van_str = request.args.get('datum_van', '').strip()
    datum_tot_str = request.args.get('datum_tot', '').strip()
    gebruiker = request.args.get('gebruiker', '').strip()
    operatie = request.args.get('operatie', '').strip()
    tabel = request.args.get('tabel', '').strip()
    filter_org_id = request.args.get('filter_organisatie_id', None, type=int)
    toon_logins = request.args.get('toon_logins', '').strip().lower() == 'true'

    query = AuditLog.query
    
    # Multi-tenancy filter
    if current_user.rol == 'platformbeheerder':
        if filter_org_id:
            query = query.filter_by(organisatie_id=filter_org_id)
    else:
        query = query.filter_by(organisatie_id=org_id)
        
    # Filters
    if not toon_logins:
        pattern = '{"oude_waarden": {"laatste_login": %}, "nieuwe_waarden": {"laatste_login": %}}'
        query = query.filter(
            db.not_(
                db.and_(
                    AuditLog.tabel == 'users',
                    AuditLog.operatie == 'UPDATE',
                    AuditLog.details.isnot(None),
                    AuditLog.details.like(pattern)
                )
            )
        )

    if datum_van_str:
        try:
            dt_van = datetime.strptime(datum_van_str, '%Y-%m-%d')
            query = query.filter(AuditLog.timestamp >= dt_van)
        except ValueError:
            pass
            
    if datum_tot_str:
        try:
            dt_tot = datetime.strptime(datum_tot_str, '%Y-%m-%d')
            dt_tot = datetime.combine(dt_tot, time.max)
            query = query.filter(AuditLog.timestamp <= dt_tot)
        except ValueError:
            pass
            
    if gebruiker:
        if gebruiker.lower() == 'systeem':
            query = query.filter(db.or_(AuditLog.gebruiker.ilike('systeem'), AuditLog.gebruiker.is_(None)))
        else:
            query = query.filter(AuditLog.gebruiker == gebruiker)
        
    if operatie:
        query = query.filter_by(operatie=operatie)
        
    if tabel:
        query = query.filter(AuditLog.tabel == tabel)
        
    # Sortering toepassen
    if sort_by == 'gebruiker':
        order_col = db.func.lower(AuditLog.gebruiker).desc() if direction == 'desc' else db.func.lower(AuditLog.gebruiker).asc()
        query = query.order_by(order_col, AuditLog.timestamp.desc())
    elif sort_by == 'operatie':
        order_col = AuditLog.operatie.desc() if direction == 'desc' else AuditLog.operatie.asc()
        query = query.order_by(order_col, AuditLog.timestamp.desc())
    elif sort_by == 'tabel':
        order_col = AuditLog.tabel.desc() if direction == 'desc' else AuditLog.tabel.asc()
        query = query.order_by(order_col, AuditLog.timestamp.desc())
    elif sort_by == 'record_id':
        order_col = AuditLog.record_id.desc() if direction == 'desc' else AuditLog.record_id.asc()
        query = query.order_by(order_col, AuditLog.timestamp.desc())
    elif sort_by == 'organisatie':
        query = query.outerjoin(Organisatie, AuditLog.organisatie_id == Organisatie.id)
        order_col = Organisatie.naam.desc() if direction == 'desc' else Organisatie.naam.asc()
        query = query.order_by(order_col, AuditLog.timestamp.desc())
    else:  # sort_by == 'timestamp'
        order_col = AuditLog.timestamp.desc() if direction == 'desc' else AuditLog.timestamp.asc()
        query = query.order_by(order_col, AuditLog.id.desc() if direction == 'desc' else AuditLog.id.asc())
    
    # Paginatie
    pagination = query.paginate(page=page, per_page=50, error_out=False)
    logs = pagination.items
    
    import json
    for log in logs:
        try:
            log.parsed_details = json.loads(log.details) if log.details else {}
        except Exception:
            log.parsed_details = {}
    
    # Voor platformbeheerders, lijst met alle organisaties voor de filter-dropdown
    organisaties = []
    if current_user.rol == 'platformbeheerder':
        organisaties = Organisatie.query.order_by(Organisatie.naam).all()

    # Bepaal unieke gebruikers en tabellen voor de filter-dropdowns (alfabetisch gesorteerd)
    gebruikers_query = db.session.query(AuditLog.gebruiker).filter(AuditLog.gebruiker.isnot(None)).distinct()
    tabellen_query = db.session.query(AuditLog.tabel).filter(AuditLog.tabel.isnot(None)).distinct()

    if current_user.rol != 'platformbeheerder':
        gebruikers_query = gebruikers_query.filter(AuditLog.organisatie_id == org_id)
        tabellen_query = tabellen_query.filter(AuditLog.organisatie_id == org_id)

    gebruikers_set = set(r[0] for r in gebruikers_query.all() if r[0])
    tabellen_set = set(r[0] for r in tabellen_query.all() if r[0])

    unnamed_query = db.session.query(AuditLog.id).filter(AuditLog.gebruiker.is_(None))
    if current_user.rol != 'platformbeheerder':
        unnamed_query = unnamed_query.filter(AuditLog.organisatie_id == org_id)
    if unnamed_query.first():
        gebruikers_set.add('Systeem')

    if gebruiker:
        gebruikers_set.add(gebruiker)
    if tabel:
        tabellen_set.add(tabel)

    beschikbare_gebruikers = sorted(list(gebruikers_set), key=lambda s: s.lower())
    beschikbare_tabellen = sorted(list(tabellen_set), key=lambda s: s.lower())
        
    return render_template(
        'admin/audit_logs.html',
        logs=logs,
        pagination=pagination,
        organisaties=organisaties,
        beschikbare_gebruikers=beschikbare_gebruikers,
        beschikbare_tabellen=beschikbare_tabellen,
        datum_van=datum_van_str,
        datum_tot=datum_tot_str,
        gebruiker=gebruiker,
        operatie=operatie,
        tabel=tabel,
        filter_organisatie_id=filter_org_id,
        toon_logins=toon_logins,
        sort_by=sort_by,
        direction=direction
    )


@admin_bp.route('/audit-log/opschonen', methods=['POST'])
@login_required
@platform_admin_required
def audit_log_opschonen():
    from models.audit import AuditLog
    from datetime import datetime, timedelta, timezone
    
    grens = datetime.now(timezone.utc) - timedelta(days=365)
    try:
        aantal = AuditLog.query.filter(AuditLog.timestamp < grens).delete()
        db.session.commit()
        flash(f'Succesvol {aantal} oude audit logs (ouder dan 365 dagen) verwijderd.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Fout bij het opschonen van audit logs: {str(e)}', 'danger')
        
    return redirect(url_for('admin.audit_log'))


# ─── E-mailsjablonen ─────────────────────────────────────────────────────────

@admin_bp.route('/emailsjablonen')
@login_required
@admin_required
def emailsjablonen():
    from utils.tenant import get_huidige_organisatie_id
    from models.email_template import EmailTemplate, ensure_default_email_templates
    org_id = get_huidige_organisatie_id()
    if not org_id:
        flash("Geen organisatie geselecteerd.", "warning")
        return redirect(url_for('reg.lijst'))

    ensure_default_email_templates(org_id)
    templates = EmailTemplate.query.filter_by(organisatie_id=org_id).order_by(EmailTemplate.naam).all()
    return render_template('admin/emailsjablonen.html', templates=templates)


@admin_bp.route('/emailsjablonen/<int:template_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def emailsjablonen_wijzigen(template_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.email_template import EmailTemplate
    from datetime import datetime, timezone

    org_id = get_huidige_organisatie_id()
    tpl = db.get_or_404(EmailTemplate, template_id)
    if tpl.organisatie_id != org_id:
        flash("Sjabloon behoort niet tot de huidige organisatie.", "danger")
        return redirect(url_for('admin.emailsjablonen'))

    if request.method == 'POST':
        onderwerp = request.form.get('onderwerp', '').strip()
        inhoud = request.form.get('inhoud', '').strip()

        if not onderwerp or not inhoud:
            flash('Onderwerp en inhoud zijn verplicht.', 'danger')
            return render_template('admin/emailsjabloon_form.html', template=tpl)

        tpl.onderwerp = onderwerp
        tpl.inhoud = inhoud
        tpl.gewijzigd_op = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'E-mailsjabloon "{tpl.naam}" succesvol opgeslagen.', 'success')
        return redirect(url_for('admin.emailsjablonen'))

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
        'admin/emailsjabloon_form.html',
        template=tpl,
        preview_onderwerp=preview_onderwerp,
        preview_inhoud=preview_inhoud,
        vandaag_str=sample_context['datum']
    )


@admin_bp.route('/emailsjablonen/<int:template_id>/herstel', methods=['POST'])
@login_required
@admin_required
def emailsjablonen_herstellen(template_id):
    from utils.tenant import get_huidige_organisatie_id
    from models.email_template import EmailTemplate
    from datetime import datetime, timezone

    org_id = get_huidige_organisatie_id()
    tpl = db.get_or_404(EmailTemplate, template_id)
    if tpl.organisatie_id != org_id:
        flash("Sjabloon behoort niet tot de huidige organisatie.", "danger")
        return redirect(url_for('admin.emailsjablonen'))

    defaults = EmailTemplate.get_default_templates()
    if tpl.sleutel in defaults:
        default_data = defaults[tpl.sleutel]
        tpl.onderwerp = default_data['onderwerp']
        tpl.inhoud = default_data['inhoud']
        tpl.naam = default_data['naam']
        tpl.beschrijving = default_data['beschrijving']
        tpl.beschikbare_variabelen = default_data['beschikbare_variabelen']
        tpl.gewijzigd_op = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'Sjabloon "{tpl.naam}" is hersteld naar de standaardtekst.', 'info')
    else:
        flash(f'Geen standaardwaarden gevonden voor sjabloon "{tpl.naam}".', 'warning')

    return redirect(url_for('admin.emailsjablonen_wijzigen', template_id=tpl.id))


# ─── Communicatie & Mededelingen ─────────────────────────────────────────────

@admin_bp.route('/communicatie', methods=['GET', 'POST'])
@login_required
@permission_required(FEATURE_COMMUNICATIE, ACCESS_WRITE)
def communicatie():
    """
    Beheerders kunnen een aankondiging of e-mail versturen naar alle actieve gebruikers
    van hun eigen organisatie.
    """
    from utils.mail import verstuur_email
    from utils.tenant import get_huidige_organisatie_id
    from models.organisatie import Organisatie, UserOrganisatie
    from models.group import Group, UserGroup

    org_id = get_huidige_organisatie_id()
    if not org_id:
        flash('Geen actieve organisatie geselecteerd.', 'warning')
        return redirect(url_for('reg.lijst'))

    organisatie = db.get_or_404(Organisatie, org_id)

    # Haal alle actieve gebruikers van deze organisatie op
    uos = (
        UserOrganisatie.query
        .join(User, UserOrganisatie.user_id == User.id)
        .filter(
            UserOrganisatie.organisatie_id == org_id,
            UserOrganisatie.actief == True,
            User.actief == True
        )
        .all()
    )

    user_ids = [uo.user_id for uo in uos]
    user_groups_map = {}
    if user_ids:
        group_links = (
            db.session.query(UserGroup.user_id, Group.naam)
            .join(Group, UserGroup.groep_id == Group.id)
            .filter(
                Group.organisatie_id == org_id,
                Group.actief == True,
                UserGroup.user_id.in_(user_ids)
            )
            .all()
        )
        for uid, gnaam in group_links:
            if uid not in user_groups_map:
                user_groups_map[uid] = []
            user_groups_map[uid].append(gnaam)

    gebruikers_lijst = []
    gebruikers_zonder_email = []
    for uo in uos:
        email = (uo.user.email or '').strip().lower()
        g_names = user_groups_map.get(uo.user_id, [])
        # Bepaal beheerderstatus puur en alleen op basis van actief groepslidmaatschap
        is_beh = any(g.lower() in ('beheerders', 'platformbeheerders') for g in g_names)

        if not email:
            gebruikers_zonder_email.append({
                'user': uo.user,
                'naam': uo.user.naam or uo.user.gebruikersnaam or 'Geen naam',
                'groepen': g_names,
                'is_beheerder': is_beh
            })
            continue

        gebruikers_lijst.append({
            'user': uo.user,
            'email': email,
            'naam': uo.user.naam or email,
            'groepen': g_names,
            'is_beheerder': is_beh
        })
    gebruikers_lijst.sort(key=lambda x: (x['naam'] or '').lower())
    gebruikers_zonder_email.sort(key=lambda x: (x['naam'] or '').lower())

    from models.communicatie import CommunicatieLog
    from datetime import datetime, timezone
    import json
    historiek = CommunicatieLog.query.filter_by(organisatie_id=org_id).order_by(CommunicatieLog.verzonden_op.desc()).all()

    doelgroep = request.form.get('doelgroep', 'alle') if request.method == 'POST' else request.args.get('doelgroep', 'alle')

    if request.method == 'POST':
        onderwerp = (request.form.get('onderwerp') or '').strip()
        bericht = (request.form.get('bericht') or '').strip()
        actie = (request.form.get('actie') or 'verzenden').strip()

        # Filter op basis van geselecteerde doelgroep
        if doelgroep == 'beheerders':
            geselecteerde_gebruikers = [g for g in gebruikers_lijst if g['is_beheerder']]
        elif doelgroep == 'medewerkers':
            geselecteerde_gebruikers = [g for g in gebruikers_lijst if not g['is_beheerder']]
        else:
            geselecteerde_gebruikers = gebruikers_lijst

        if not onderwerp:
            flash('Onderwerp is verplicht.', 'danger')
            return render_template(
                'admin/communicatie.html',
                organisatie=organisatie,
                gebruikers=gebruikers_lijst,
                gebruikers_zonder_email=gebruikers_zonder_email,
                historiek=historiek,
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                bericht=bericht
            )

        if not bericht:
            flash('Berichttekst is verplicht.', 'danger')
            return render_template(
                'admin/communicatie.html',
                organisatie=organisatie,
                gebruikers=gebruikers_lijst,
                gebruikers_zonder_email=gebruikers_zonder_email,
                historiek=historiek,
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                bericht=bericht
            )

        if actie == 'test':
            test_email = current_user.email if (current_user and current_user.is_authenticated) else None
            if not test_email:
                flash('Uw gebruikersaccount heeft geen e-mailadres geconfigureerd om een testmail naar te sturen.', 'warning')
                return render_template(
                    'admin/communicatie.html',
                    organisatie=organisatie,
                    gebruikers=gebruikers_lijst,
                    gebruikers_zonder_email=gebruikers_zonder_email,
                    historiek=historiek,
                    doelgroep=doelgroep,
                    onderwerp=onderwerp,
                    bericht=bericht
                )
            try:
                doelgroep_labels = {
                    'alle': f'Alle actieve gebruikers ({len(gebruikers_lijst)} personen)',
                    'beheerders': f'Enkel beheerders ({len([g for g in gebruikers_lijst if g["is_beheerder"]])} personen)',
                    'medewerkers': f'Enkel medewerkers/lezers ({len([g for g in gebruikers_lijst if not g["is_beheerder"]])} personen)'
                }
                doelgroep_tekst = doelgroep_labels.get(doelgroep, doelgroep)
                test_onderwerp = f"[PROEFMAIL] {onderwerp}"
                test_inhoud = (
                    f"--- DIT IS EEN TEST- / PROEFMAIL ---\n"
                    f"Afzender: {current_user.naam or test_email} ({test_email})\n"
                    f"Organisatie: {organisatie.naam}\n"
                    f"Doelgroep bij definitieve verzending: {doelgroep_tekst}\n"
                    f"------------------------------------------------------------\n\n"
                    f"{bericht}"
                )
                verstuur_email([test_email], test_onderwerp, test_inhoud)
                flash(f'Proefmail succesvol verzonden naar uw eigen e-mailadres ({test_email}). Controleer uw inbox.', 'info')
            except Exception as e:
                flash(f'Fout bij versturen van test-e-mail: {str(e)}', 'danger')
            return render_template(
                'admin/communicatie.html',
                organisatie=organisatie,
                gebruikers=gebruikers_lijst,
                gebruikers_zonder_email=gebruikers_zonder_email,
                historiek=historiek,
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                bericht=bericht
            )

        if not geselecteerde_gebruikers:
            flash('Er zijn geen actieve gebruikers gevonden binnen de gekozen doelgroep.', 'warning')
            return render_template(
                'admin/communicatie.html',
                organisatie=organisatie,
                gebruikers=gebruikers_lijst,
                gebruikers_zonder_email=gebruikers_zonder_email,
                historiek=historiek,
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                bericht=bericht
            )

        email_adressen = list({g['email'] for g in geselecteerde_gebruikers})

        try:
            success, msg = verstuur_email(email_adressen, onderwerp, bericht, als_bcc=True)

            # Bewaar in communicatie_logs met metadata
            log_entry = CommunicatieLog(
                organisatie_id=org_id,
                afzender_id=current_user.id if current_user.is_authenticated else None,
                afzender_naam=current_user.naam or current_user.email,
                afzender_email=current_user.email,
                type='organisatie',
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                inhoud=bericht,
                ontvangers_json=json.dumps([{
                    'naam': g['naam'],
                    'email': g['email'],
                    'rol': g.get('rol'),
                    'groepen': g.get('groepen', []),
                    'is_beheerder': g['is_beheerder']
                } for g in geselecteerde_gebruikers]),
                aantal_ontvangers=len(email_adressen),
                status='verzonden',
                verzonden_op=datetime.now(timezone.utc)
            )
            db.session.add(log_entry)
            db.session.commit()

            flash(f'E-mail succesvol verzonden naar {len(email_adressen)} gebruiker(s) van {organisatie.naam}.', 'success')
            return redirect(url_for('admin.communicatie'))
        except Exception as e:
            flash(f'Fout bij versturen van e-mail: {str(e)}', 'danger')
            return render_template(
                'admin/communicatie.html',
                organisatie=organisatie,
                gebruikers=gebruikers_lijst,
                gebruikers_zonder_email=gebruikers_zonder_email,
                historiek=historiek,
                doelgroep=doelgroep,
                onderwerp=onderwerp,
                bericht=bericht
            )

    return render_template(
        'admin/communicatie.html',
        organisatie=organisatie,
        gebruikers=gebruikers_lijst,
        gebruikers_zonder_email=gebruikers_zonder_email,
        historiek=historiek,
        doelgroep=doelgroep,
        onderwerp='',
        bericht=''
    )


@admin_bp.route('/communicatie/log/<int:log_id>')
@login_required
@permission_required(FEATURE_COMMUNICATIE, ACCESS_READ)
def communicatie_log_detail(log_id):
    """Detailweergave van een verzonden communicatiebericht voor organisatiebeheerders."""
    from models.communicatie import CommunicatieLog
    from utils.tenant import get_huidige_organisatie_id
    from flask import jsonify
    org_id = get_huidige_organisatie_id()
    log = CommunicatieLog.query.get_or_404(log_id)

    # Beheerders mogen enkel de historiek van hun eigen organisatie zien (tenzij platformbeheerder)
    if current_user.rol != ROLE_PLATFORMBEHEERDER and log.organisatie_id != org_id:
        flash("U heeft geen toegang tot dit communicatiebericht.", "danger")
        return redirect(url_for('admin.communicatie'))

    if request.is_json or request.args.get('format') == 'json':
        return jsonify({
            'id': log.id,
            'onderwerp': log.onderwerp,
            'inhoud': log.inhoud,
            'afzender_naam': log.afzender_naam,
            'afzender_email': log.afzender_email,
            'type': log.type,
            'doelgroep': log.doelgroep,
            'organisatie': log.organisatie.naam if log.organisatie else 'Eigen organisatie',
            'aantal_ontvangers': log.aantal_ontvangers,
            'verzonden_op': log.geformatteerde_datum,
            'ontvangers': log.ontvangers_lijst
        })
    return render_template('admin/communicatie_detail.html', log=log)


# ─── Deelnemers ─────────────────────────────────────────────────────────────

@admin_bp.route('/deelnemers')
@login_required
@admin_required
def deelnemers():
    from utils.tenant import filter_op_organisatie, get_huidige_organisatie_id
    from utils.stamgegevens import get_usage_counts
    org_id = get_huidige_organisatie_id()
    status_filter = request.args.get('status', 'alle').strip().lower()
    if status_filter not in ('actief', 'inactief', 'alle'):
        status_filter = 'alle'
    zoekterm = request.args.get('q', '').strip()

    query = filter_op_organisatie(Deelnemer.query, Deelnemer).options(
        db.joinedload(Deelnemer.leeftijdscategorie),
        db.joinedload(Deelnemer.toestel)
    )
    if status_filter == 'actief':
        query = query.filter(Deelnemer.actief == True)
    elif status_filter == 'inactief':
        query = query.filter(Deelnemer.actief == False)

    if zoekterm:
        query = query.filter(
            db.or_(
                Deelnemer.naam.ilike(f'%{zoekterm}%'),
                Deelnemer.postcode.ilike(f'%{zoekterm}%')
            )
        )

    items = query.order_by(Deelnemer.naam.asc()).all()
    usage_counts = get_usage_counts(Deelnemer, org_id)
    return render_template('admin/deelnemers.html', items=items, usage_counts=usage_counts, status_filter=status_filter, zoekterm=zoekterm)


@admin_bp.route('/deelnemers/nieuw', methods=['GET', 'POST'])
@login_required
@admin_required
def deelnemer_nieuw():
    from utils.tenant import get_huidige_organisatie_id, set_organisatie_id_op_model
    org_id = get_huidige_organisatie_id()

    leeftijdscategorieën = AgeCategory.query.filter_by(organisatie_id=org_id, actief=True).order_by(AgeCategory.volgorde, AgeCategory.naam).all()
    toestellen = Device.query.filter_by(organisatie_id=org_id, actief=True).order_by(Device.volgorde, Device.naam).all()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        postcode = request.form.get('postcode', '').strip() or None
        leeftijdscategorie_id = request.form.get('leeftijdscategorie_id', type=int) or None
        toestel_id = request.form.get('toestel_id', type=int) or None

        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/deelnemer_form.html', actie='Nieuwe', item=None, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        existing = Deelnemer.query.filter_by(organisatie_id=org_id, naam=naam).first()
        if existing:
            flash(f'Er bestaat al een deelnemer met de naam "{naam}".', 'danger')
            return render_template('admin/deelnemer_form.html', actie='Nieuwe', item=None, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        if leeftijdscategorie_id:
            lc = db.session.get(AgeCategory, leeftijdscategorie_id)
            if not lc or lc.organisatie_id != org_id:
                flash('Ongeldige leeftijdscategorie geselecteerd.', 'danger')
                return render_template('admin/deelnemer_form.html', actie='Nieuwe', item=None, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        if toestel_id:
            dev = db.session.get(Device, toestel_id)
            if not dev or dev.organisatie_id != org_id:
                flash('Ongeldig toestel geselecteerd.', 'danger')
                return render_template('admin/deelnemer_form.html', actie='Nieuwe', item=None, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        actief = request.form.get('actief') == 'on' if 'actief' in request.form else True
        item = Deelnemer(naam=naam, postcode=postcode, leeftijdscategorie_id=leeftijdscategorie_id, toestel_id=toestel_id, actief=actief)
        set_organisatie_id_op_model(item)
        db.session.add(item)
        db.session.commit()
        flash(f'Deelnemer {naam} succesvol toegevoegd.', 'success')
        return redirect(url_for('admin.deelnemers'))

    return render_template('admin/deelnemer_form.html', actie='Nieuwe', item=None, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)


@admin_bp.route('/deelnemers/<int:item_id>/wijzig', methods=['GET', 'POST'])
@login_required
@admin_required
def deelnemer_wijzigen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from flask import abort
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Deelnemer, item_id)

    if item.organisatie_id != org_id:
        abort(403)

    leeftijdscategorieën = AgeCategory.query.filter(
        AgeCategory.organisatie_id == org_id,
        db.or_(AgeCategory.actief == True, AgeCategory.id == item.leeftijdscategorie_id)
    ).order_by(AgeCategory.volgorde, AgeCategory.naam).all()

    toestellen = Device.query.filter(
        Device.organisatie_id == org_id,
        db.or_(Device.actief == True, Device.id == item.toestel_id)
    ).order_by(Device.volgorde, Device.naam).all()

    if request.method == 'POST':
        naam = request.form.get('naam', '').strip()
        postcode = request.form.get('postcode', '').strip() or None
        leeftijdscategorie_id = request.form.get('leeftijdscategorie_id', type=int) or None
        toestel_id = request.form.get('toestel_id', type=int) or None

        if not naam:
            flash('Naam is verplicht.', 'danger')
            return render_template('admin/deelnemer_form.html', actie='Wijzigen', item=item, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        existing = Deelnemer.query.filter(Deelnemer.organisatie_id == org_id, Deelnemer.naam == naam, Deelnemer.id != item_id).first()
        if existing:
            flash(f'Er bestaat al een andere deelnemer met de naam "{naam}".', 'danger')
            return render_template('admin/deelnemer_form.html', actie='Wijzigen', item=item, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        if leeftijdscategorie_id:
            lc = db.session.get(AgeCategory, leeftijdscategorie_id)
            if not lc or lc.organisatie_id != org_id:
                flash('Ongeldige leeftijdscategorie geselecteerd.', 'danger')
                return render_template('admin/deelnemer_form.html', actie='Wijzigen', item=item, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        if toestel_id:
            dev = db.session.get(Device, toestel_id)
            if not dev or dev.organisatie_id != org_id:
                flash('Ongeldig toestel geselecteerd.', 'danger')
                return render_template('admin/deelnemer_form.html', actie='Wijzigen', item=item, form_data=request.form, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)

        item.naam = naam
        item.postcode = postcode
        item.leeftijdscategorie_id = leeftijdscategorie_id
        item.toestel_id = toestel_id
        item.actief = request.form.get('actief') == 'on'
        db.session.commit()
        flash(f'Deelnemer {item.naam} bijgewerkt.', 'success')
        return redirect(url_for('admin.deelnemers'))

    return render_template('admin/deelnemer_form.html', actie='Wijzigen', item=item, terug_url=url_for('admin.deelnemers'), leeftijdscategorieën=leeftijdscategorieën, toestellen=toestellen)


@admin_bp.route('/deelnemers/<int:item_id>/toggle')
@login_required
@admin_required
def deelnemer_toggle(item_id):
    from utils.stamgegevens import toggle_stamgegeven_status
    from utils.tenant import get_huidige_organisatie_id
    org_id = get_huidige_organisatie_id()
    naam, actief = toggle_stamgegeven_status(Deelnemer, item_id, org_id)
    status_msg = 'geactiveerd' if actief else 'gedeactiveerd'
    flash(f'Deelnemer {naam} {status_msg}.', 'info')
    status_param = request.args.get('status')
    q_param = request.args.get('q')
    return redirect(url_for('admin.deelnemers', status=status_param, q=q_param))


@admin_bp.route('/deelnemers/<int:item_id>/verwijderen', methods=['POST'])
@login_required
@admin_required
def deelnemer_verwijderen(item_id):
    from utils.tenant import get_huidige_organisatie_id
    from utils.stamgegevens import get_usage_counts
    from flask import abort
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Deelnemer, item_id)

    if item.organisatie_id != org_id:
        abort(403)

    usage = get_usage_counts(Deelnemer, org_id).get(item.id, 0)
    if usage > 0:
        flash(f'Kan deelnemer {item.naam} niet verwijderen omdat deze gekoppeld is aan {usage} activiteit(en). Deactiveer de deelnemer in de plaats.', 'warning')
        return redirect(url_for('admin.deelnemers'))

    naam = item.naam
    db.session.delete(item)
    db.session.commit()
    flash(f'Deelnemer {naam} is verwijderd.', 'success')
    return redirect(url_for('admin.deelnemers'))


# ─── AJAX / LOV endpoints voor Deelnemers ─────────────────────────────────

@admin_bp.route('/deelnemers/api/snel-toevoegen', methods=['POST'])
@login_required
def deelnemer_snel_toevoegen():
    """Snelle endpoint om direct vanuit de agenda LOV een nieuwe deelnemer aan te maken."""
    from utils.tenant import get_huidige_organisatie_id, set_organisatie_id_op_model
    from flask import jsonify
    org_id = get_huidige_organisatie_id()

    payload = request.json if request.is_json else request.form
    naam = (payload.get('naam') or '').strip()
    if not naam:
        return jsonify({'success': False, 'error': 'Naam is verplicht'}), 400

    postcode = (payload.get('postcode') or '').strip() or None
    leeftijdscategorie_id = payload.get('leeftijdscategorie_id')
    try:
        leeftijdscategorie_id = int(leeftijdscategorie_id) if leeftijdscategorie_id else None
    except (ValueError, TypeError):
        leeftijdscategorie_id = None

    toestel_id = payload.get('toestel_id')
    try:
        toestel_id = int(toestel_id) if toestel_id else None
    except (ValueError, TypeError):
        toestel_id = None

    if leeftijdscategorie_id:
        lc = db.session.get(AgeCategory, leeftijdscategorie_id)
        if not lc or lc.organisatie_id != org_id:
            leeftijdscategorie_id = None

    if toestel_id:
        dev = db.session.get(Device, toestel_id)
        if not dev or dev.organisatie_id != org_id:
            toestel_id = None

    existing = Deelnemer.query.filter_by(organisatie_id=org_id, naam=naam).first()
    if existing:
        if not existing.actief:
            existing.actief = True
        if postcode and not existing.postcode:
            existing.postcode = postcode
        if leeftijdscategorie_id and not existing.leeftijdscategorie_id:
            existing.leeftijdscategorie_id = leeftijdscategorie_id
        if toestel_id and not existing.toestel_id:
            existing.toestel_id = toestel_id
        db.session.commit()
        return jsonify({
            'success': True,
            'id': existing.id,
            'naam': existing.naam,
            'postcode': existing.postcode or '',
            'leeftijdscategorie_id': existing.leeftijdscategorie_id,
            'leeftijdscategorie': existing.effectieve_leeftijdscategorie or '',
            'toestel_id': existing.toestel_id,
            'toestel': existing.effectief_toestel or '',
            'bestaand': True
        })

    nieuw = Deelnemer(
        naam=naam,
        postcode=postcode,
        leeftijdscategorie_id=leeftijdscategorie_id,
        toestel_id=toestel_id,
        actief=True
    )
    set_organisatie_id_op_model(nieuw)
    db.session.add(nieuw)
    db.session.commit()

    return jsonify({
        'success': True,
        'id': nieuw.id,
        'naam': nieuw.naam,
        'postcode': nieuw.postcode or '',
        'leeftijdscategorie_id': nieuw.leeftijdscategorie_id,
        'leeftijdscategorie': nieuw.effectieve_leeftijdscategorie or '',
        'toestel_id': nieuw.toestel_id,
        'toestel': nieuw.effectief_toestel or '',
        'bestaand': False
    }), 201


@admin_bp.route('/deelnemers/api/<int:item_id>/wijzig_ajax', methods=['POST'])
@login_required
def deelnemer_wijzig_ajax(item_id):
    """Snelle endpoint om vanuit de agenda widget een deelnemer te bewerken."""
    from utils.tenant import get_huidige_organisatie_id
    from flask import jsonify
    org_id = get_huidige_organisatie_id()
    item = db.get_or_404(Deelnemer, item_id)

    if item.organisatie_id != org_id:
        return jsonify({'success': False, 'error': 'Geen toegang'}), 403

    payload = request.json if request.is_json else request.form
    naam = (payload.get('naam') or '').strip()
    if not naam:
        return jsonify({'success': False, 'error': 'Naam is verplicht'}), 400

    existing = Deelnemer.query.filter(Deelnemer.organisatie_id == org_id, Deelnemer.naam == naam, Deelnemer.id != item_id).first()
    if existing:
        return jsonify({'success': False, 'error': f'Er bestaat al een andere deelnemer met de naam "{naam}".'}), 400

    item.naam = naam

    if 'postcode' in payload:
        item.postcode = (payload.get('postcode') or '').strip() or None

    if 'leeftijdscategorie_id' in payload:
        try:
            lc_id = int(payload.get('leeftijdscategorie_id')) if payload.get('leeftijdscategorie_id') else None
        except (ValueError, TypeError):
            lc_id = None
        if lc_id:
            lc = db.session.get(AgeCategory, lc_id)
            if lc and lc.organisatie_id == org_id:
                item.leeftijdscategorie_id = lc_id
            else:
                item.leeftijdscategorie_id = None
        else:
            item.leeftijdscategorie_id = None

    if 'toestel_id' in payload:
        try:
            t_id = int(payload.get('toestel_id')) if payload.get('toestel_id') else None
        except (ValueError, TypeError):
            t_id = None
        if t_id:
            dev = db.session.get(Device, t_id)
            if dev and dev.organisatie_id == org_id:
                item.toestel_id = t_id
            else:
                item.toestel_id = None
        else:
            item.toestel_id = None

    db.session.commit()

    return jsonify({
        'success': True,
        'id': item.id,
        'naam': item.naam,
        'postcode': item.postcode or '',
        'leeftijdscategorie_id': item.leeftijdscategorie_id,
        'leeftijdscategorie': item.effectieve_leeftijdscategorie or '',
        'toestel_id': item.toestel_id,
        'toestel': item.effectief_toestel or ''
    })


@admin_bp.route('/deelnemers/api/zoeken')
@login_required
def deelnemers_api_zoeken():
    """Realtime LOV zoekendpoint voor actieve deelnemers in huidige organisatie."""
    from utils.tenant import filter_op_organisatie
    from flask import jsonify
    q = request.args.get('q', '').strip()
    query = filter_op_organisatie(Deelnemer.query.filter_by(actief=True), Deelnemer).options(
        db.joinedload(Deelnemer.leeftijdscategorie),
        db.joinedload(Deelnemer.toestel)
    )
    if q:
        query = query.filter(
            db.or_(
                Deelnemer.naam.ilike(f'%{q}%'),
                Deelnemer.postcode.ilike(f'%{q}%')
            )
        )
    deelnemers = query.order_by(Deelnemer.naam.asc()).limit(30).all()
    return jsonify([
        {
            'id': d.id,
            'naam': d.naam,
            'postcode': d.postcode or '',
            'leeftijdscategorie_id': d.leeftijdscategorie_id,
            'leeftijdscategorie': d.effectieve_leeftijdscategorie or '',
            'toestel_id': d.toestel_id,
            'toestel': d.effectief_toestel or ''
        }
        for d in deelnemers
    ])


# ---------------------------------------------------------------------------
# Organisatie-instellingen (voor lokale beheerders)
# ---------------------------------------------------------------------------

@admin_bp.route('/instellingen', methods=['GET', 'POST'])
@login_required
@admin_required
def instellingen():
    """Algemene instellingen van de actieve organisatie beheren."""
    from utils.tenant import get_huidige_organisatie
    org = get_huidige_organisatie()
    if not org:
        flash('Geen actieve organisatie geselecteerd.', 'danger')
        return redirect(url_for('reg.lijst'))

    if request.method == 'POST':
        org.registreer_postcode = request.form.get('registreer_postcode') == 'on'
        db.session.commit()
        flash('Organisatie-instellingen opgeslagen.', 'success')
        return redirect(url_for('admin.instellingen'))

    return render_template('admin/instellingen.html', org=org)
