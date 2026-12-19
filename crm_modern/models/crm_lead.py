import re
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import date_utils, html2plaintext, plaintext2html
from odoo.tools.sql import escape_psql




class CrmLead(models.Model):
    _inherit = 'crm.lead'

    cm_description_preview = fields.Char(compute='_compute_cm_description_preview')

    @api.depends('description')
    def _compute_cm_description_preview(self):
        for lead in self:
            text = ' '.join(html2plaintext(lead.description or '').split())
            lead.cm_description_preview = text[:157].rstrip() + '…' if len(text) > 160 else text

    @api.model_create_multi
    def create(self, vals_list):
        """A lead / opportunity can be saved from a name, company, contact, email or phone."""
        for vals in vals_list:
            if (vals.get('name') or '').strip():
                continue
            fallback = (
                vals.get('contact_name')
                or vals.get('partner_name')
                or vals.get('email_from')
                or vals.get('phone')
                or ''
            )
            fallback = (fallback or '').strip()
            if not fallback:
                fallback = self.env._('New opportunity') if vals.get('type') == 'opportunity' else self.env._('New lead')
            vals['name'] = fallback
        return super().create(vals_list)


    @api.model
    def crm_modern_dashboard_data(self, days=30):
        """CRM overview metrics and trends, aggregated under the current user's rights."""
        if days not in (7, 30, 90):
            raise UserError(self.env._("Choose a 7, 30, or 90 day dashboard period."))

        Lead = self.env['crm.lead'].with_context(active_test=False)
        today = fields.Date.context_today(self)
        month_start = date_utils.start_of(today, 'month')
        period_start = date_utils.subtract(today, days=days - 1)
        opportunity_domain = [('type', '=', 'opportunity'), ('active', '=', True), ('won_status', '=', 'pending')]

        stages = self.env['crm.stage'].search_read(
            [], ['name', 'sequence', 'fold', 'is_won'], order='sequence, id')
        stage_rows = Lead._read_group(
            opportunity_domain, ['stage_id'], ['__count', 'expected_revenue:sum'])
        stage_stats = {
            stage.id: {'count': count, 'amount': amount or 0.0}
            for stage, count, amount in stage_rows if stage
        }
        stage_data = [{
            'id': stage['id'],
            'name': stage['name'],
            'count': stage_stats.get(stage['id'], {}).get('count', 0),
            'amount': stage_stats.get(stage['id'], {}).get('amount', 0.0),
        } for stage in stages if not stage.get('is_won')]

        total_rows = Lead._read_group(
            opportunity_domain, [], ['__count', 'expected_revenue:sum', 'prorated_revenue:sum'])
        open_count, pipeline_amount, weighted_pipeline = total_rows[0] if total_rows else (0, 0.0, 0.0)
        owner_rows = Lead._read_group(
            opportunity_domain, ['user_id'], ['__count', 'expected_revenue:sum'])
        owners = [{
            'id': owner.id if owner else 0,
            'name': owner.name if owner else self.env._('Unassigned'),
            'count': count,
            'amount': amount or 0.0,
        } for owner, count, amount in owner_rows]
        owners.sort(key=lambda owner: (owner['amount'], owner['count']), reverse=True)

        trend_start = date_utils.start_of(date_utils.subtract(today, months=5), 'month')
        trend_rows = Lead._read_group(
            [('type', '=', 'opportunity'), ('won_status', '=', 'won'), ('date_closed', '>=', trend_start)],
            ['date_closed:month'], ['__count', 'expected_revenue:sum'])
        trend_by_month = {
            fields.Date.to_date(month).strftime('%Y-%m'): {'count': count, 'amount': amount or 0.0}
            for month, count, amount in trend_rows
        }
        months = []
        for offset in range(6):
            month = date_utils.add(trend_start, months=offset)
            month_data = trend_by_month.get(month.strftime('%Y-%m'), {})
            months.append({
                'date': month.isoformat(),
                'count': month_data.get('count', 0),
                'amount': month_data.get('amount', 0.0),
            })

        closed_domain = [
            ('type', '=', 'opportunity'), ('date_closed', '>=', period_start),
            ('won_status', 'in', ['won', 'lost']),
        ]
        closed_rows = Lead._read_group(closed_domain, ['won_status'], ['__count'])
        closed = {status: count for status, count in closed_rows}
        closed_count = closed.get('won', 0) + closed.get('lost', 0)
        month_won = Lead._read_group(
            [('type', '=', 'opportunity'), ('won_status', '=', 'won'), ('date_closed', '>=', month_start)],
            [], ['__count', 'expected_revenue:sum'])
        month_won_count, month_won_amount = month_won[0] if month_won else (0, 0.0)

        Activity = self.env['mail.activity']
        activity_base = [('res_model', '=', 'crm.lead'), ('user_id', '=', self.env.uid)]
        activity_domain = activity_base + [('date_deadline', '<=', date_utils.add(today, days=7))]
        activities = Activity.search_read(
            activity_domain,
            ['summary', 'date_deadline', 'res_id', 'res_name', 'activity_type_id'],
            limit=8, order='date_deadline asc, id asc')
        overdue_count = Activity.search_count(activity_base + [('date_deadline', '<', today)])
        today_count = Activity.search_count(activity_base + [('date_deadline', '=', today)])
        upcoming_count = Activity.search_count(activity_base + [
            ('date_deadline', '>', today), ('date_deadline', '<=', date_utils.add(today, days=7)),
        ])

        deals = Lead.search_read(
            opportunity_domain,
            ['name', 'expected_revenue', 'probability', 'stage_id', 'partner_name', 'user_id', 'write_date'],
            limit=6, order='write_date desc, id desc')
        new_opportunity_count = Lead.search_count([
            ('type', '=', 'opportunity'), ('active', '=', True),
            ('create_date', '>=', fields.Datetime.to_datetime(period_start)),
        ])
        use_leads = self.env.user.has_group('crm.group_use_lead')
        leads = []
        lead_count = 0
        if use_leads:
            lead_domain = [
                ('type', '=', 'lead'), ('active', '=', True),
                ('create_date', '>=', fields.Datetime.to_datetime(period_start)),
            ]
            lead_count = Lead.search_count(lead_domain)
            leads = Lead.search_read(
                lead_domain, ['name', 'email_from', 'partner_name', 'create_date'],
                limit=5, order='create_date desc, id desc')

        return {
            'currency_id': self.env.company.currency_id.id,
            'company': self.env.company.display_name,
            'period_days': days,
            'stages': stage_data,
            'active_stage_count': sum(bool(stage['count']) for stage in stage_data),
            'open_count': open_count,
            'pipeline_amount': pipeline_amount or 0.0,
            'weighted_pipeline': weighted_pipeline or 0.0,
            'won_month_count': month_won_count,
            'won_month_amount': month_won_amount or 0.0,
            'conversion': round(closed.get('won', 0) * 100.0 / closed_count, 1) if closed_count else False,
            'closed_count': closed_count,
            'won_count': closed.get('won', 0),
            'lost_count': closed.get('lost', 0),
            'overdue_count': overdue_count,
            'today_count': today_count,
            'upcoming_count': upcoming_count,
            'new_opportunity_count': new_opportunity_count,
            'months': months,
            'owners': owners[:5],
            'activities': activities,
            'deals': deals,
            'use_leads': use_leads,
            'lead_count': lead_count,
            'leads': leads,
        }

    @api.model
    def crm_modern_features(self):
        """What the Modern CRM UI should show for the current user.

        ``use_leads`` follows CRM ▸ Settings ▸ Leads. ``sale`` is False here and
        turned on by the crm_modern_sale bridge when Sales is installed.
        """
        return {
            'use_leads': self.env.user.has_group('crm.group_use_lead'),
            'sale': False,
        }

    @api.model
    def crm_modern_team_detail(self, team_id):
        """One sales team with its member lines and each member's results inside the team."""
        team = self.env['crm.team'].browse(team_id).exists()
        if not team:
            return False
        [vals] = team.read([
            'name', 'user_id', 'alias_name', 'alias_email', 'use_leads', 'use_opportunities',
            'assignment_optout', 'company_id', 'active', 'member_warning', 'is_membership_multi',
        ])
        members = self.env['crm.team.member'].search_read(
            [('crm_team_id', '=', team.id)],
            ['user_id', 'email', 'phone', 'assignment_max', 'assignment_optout', 'lead_month_count'],
            order='id')
        user_ids = [m['user_id'][0] for m in members if m['user_id']]
        stats = {}
        Lead = self.with_context(active_test=False)
        for user, status, count, amount in Lead._read_group(
                [('type', '=', 'opportunity'), ('team_id', '=', team.id), ('user_id', 'in', user_ids)] + LIVE_OR_CLOSED,
                ['user_id', 'won_status'], ['__count', 'expected_revenue:sum']):
            row = stats.setdefault(user.id, {'open_count': 0, 'pipeline': 0.0, 'won_count': 0, 'won': 0.0})
            if status == 'won':
                row['won_count'] += count
                row['won'] += amount or 0.0
            elif status == 'pending':
                row['open_count'] += count
                row['pipeline'] += amount or 0.0
        empty = {'open_count': 0, 'pipeline': 0.0, 'won_count': 0, 'won': 0.0}
        for m in members:
            m.update(stats.get(m['user_id'] and m['user_id'][0], empty))
        # Team totals cover every opportunity of the team (also unassigned or ex-members),
        # so they match the numbers on the Sales Teams cards.
        totals = dict(empty)
        for status, count, amount in Lead._read_group(
                [('type', '=', 'opportunity'), ('team_id', '=', team.id)] + LIVE_OR_CLOSED,
                ['won_status'], ['__count', 'expected_revenue:sum']):
            if status == 'won':
                totals['won_count'] += count
                totals['won'] += amount or 0.0
            elif status == 'pending':
                totals['open_count'] += count
                totals['pipeline'] += amount or 0.0
        return {'currency_id': self.env.company.currency_id.id, 'team': vals, 'members': members, 'totals': totals}

    @api.model
    def crm_modern_view_ids(self):
        """Database ids of the native views embedded in the modern pages."""
        def ref(xmlid):
            record = self.env.ref(xmlid, raise_if_not_found=False)
            return record.id if record else False
        return {
            # utm.campaign (Odoo's own campaign views)
            'campaign_search': ref('utm.view_utm_campaign_view_search'),
            'campaign_kanban': ref('crm_modern.utm_campaign_kanban_modern') or ref('utm.utm_campaign_view_kanban'),
            'campaign_list': ref('utm.utm_campaign_view_tree'),
            # crm.lead — leads
            'lead_search': ref('crm.view_crm_case_leads_filter'),
            'lead_list': ref('crm.crm_case_tree_view_leads'),
            'lead_kanban': ref('crm_modern.crm_lead_kanban_modern') or ref('crm.view_crm_lead_kanban'),
            'lead_calendar': ref('crm.crm_case_calendar_view_leads'),
            'lead_pivot': ref('crm.crm_lead_view_pivot'),
            'lead_graph': ref('crm.crm_lead_view_graph'),
            'lead_activity': ref('crm.crm_lead_view_activity'),
            'lead_form': ref('crm_modern.crm_lead_view_form_simple_create'),
            # crm.lead — opportunities
            'opportunity_search': ref('crm.view_crm_case_opportunities_filter'),
            'opportunity_list': ref('crm.crm_case_tree_view_oppor'),
            'opportunity_kanban': ref('crm_modern.crm_lead_kanban_modern') or ref('crm.crm_case_kanban_view_leads'),
            'opportunity_calendar': ref('crm.crm_case_calendar_view_leads'),
            'opportunity_pivot': ref('crm.crm_lead_view_pivot'),
            'opportunity_graph': ref('crm.crm_lead_view_graph'),
            'opportunity_activity': ref('crm.crm_lead_view_activity'),
            'opportunity_form': ref('crm_modern.crm_lead_view_form_simple_create'),
            # sales teams / members (standard views)
            'team_search': ref('sales_team.crm_team_view_search'),
            'team_list': ref('sales_team.crm_team_view_tree'),
            'team_kanban': ref('crm_modern.crm_team_kanban_modern') or ref('sales_team.crm_team_view_kanban'),
            'member_search': ref('sales_team.crm_team_member_view_search'),
            'member_list': ref('sales_team.crm_team_member_view_tree'),
            'member_kanban': ref('crm_modern.crm_team_member_kanban_modern') or ref('sales_team.crm_team_member_view_kanban'),
            'campaign_form': ref('utm.utm_campaign_view_form'),
            # activities (mail.activity on leads / opportunities)
            'activity_search': ref('mail.mail_activity_view_search'),
            'activity_list': ref('mail.mail_activity_view_tree'),
            'activity_kanban': ref('mail.mail_activity_view_kanban_open_target'),
            'activity_calendar': ref('mail.mail_activity_view_calendar'),
            # CRM notes and email history
            'note_search': ref('crm_modern.crm_message_note_search'),
            'note_list': ref('crm_modern.crm_message_note_list'),
            'email_search': ref('crm_modern.crm_message_email_search'),
            'email_list': ref('crm_modern.crm_message_email_list'),
            'note_subtype_id': ref('mail.mt_note'),
            # configuration
            'stage_search': ref('crm.crm_lead_stage_search'),
            'stage_list': ref('crm.crm_stage_tree'),
            'atype_search': ref('mail.mail_activity_type_view_search'),
            'atype_list': ref('mail.mail_activity_type_view_tree'),
            'atype_kanban': ref('mail.mail_activity_type_view_kanban'),
            'plan_search': ref('mail.mail_activity_plan_view_search'),
            'plan_list': ref('mail.mail_activity_plan_view_tree'),
            'plan_kanban': ref('mail.mail_activity_plan_view_kanban'),
            'tag_list': ref('sales_team.sales_team_crm_tag_view_tree'),
            'lost_search': ref('crm.crm_lost_reason_view_search'),
            'lost_list': ref('crm.crm_lost_reason_view_tree'),
            # internal users (Odoo's views; create/edit uses the CRM drawer)
            'user_search': ref('base.view_users_search'),
            'user_list': ref('base.view_users_tree'),
            'user_kanban': ref('base.view_res_users_kanban'),
        }

    # ------------------------------------------------------------------
    # Quick actions of the record page (compact scheduler)
    # ------------------------------------------------------------------

    def crm_modern_schedule(self, activity_type_id, date_deadline=False, summary='', user_id=False, note=''):
        """Schedule one activity with Odoo's own activity_schedule (type defaults, chaining)."""
        self.ensure_one()
        values = {'activity_type_id': activity_type_id, 'automated': False}
        if user_id:
            values['user_id'] = user_id
        deadline = fields.Date.to_date(date_deadline) if date_deadline else None
        activity_type = self.env['mail.activity.type'].browse(activity_type_id).exists()
        if not deadline and activity_type and hasattr(activity_type, '_get_date_deadline'):
            deadline = activity_type._get_date_deadline()  # the type's "schedule after N days"
        activities = self.activity_schedule(
            date_deadline=deadline,
            summary=summary or '',
            note=plaintext2html(note) if note else '',
            **values,
        )
        return activities.ids

    # ------------------------------------------------------------------
    # CSV import (rows are parsed and mapped in the browser)
    # ------------------------------------------------------------------

    @staticmethod
    def _crm_modern_phone_key(phone):
        return re.sub(r'\D', '', phone or '')[-10:]

    @api.model
    def crm_modern_import(self, kind, rows, campaign_id, team_id=False, assign='round_robin'):
        """Create leads or opportunities for a campaign from mapped CSV rows.

        ``rows`` is a list of dicts whose keys are CRM field aliases
        (name, company, contact, email, phone, source, expected_revenue,
        probability, stage, date_deadline, priority, tags, salesperson, note).
        Duplicates (same phone or email inside the campaign) are skipped.
        With ``assign == 'round_robin'`` the records are spread in turn over the
        active members of the chosen sales team (Odoo's crm.team.member).
        """
        if kind not in ('lead', 'opportunity'):
            raise UserError(self.env._("Choose Lead or Opportunity."))
        if kind == 'lead' and not self.env.user.has_group('crm.group_use_lead'):
            # Leads are switched off in CRM settings: everything goes to the pipeline.
            kind = 'opportunity'
        campaign = self.env['utm.campaign'].browse(campaign_id).exists()
        if not campaign:
            raise UserError(self.env._("The campaign no longer exists."))
        team = self.env['crm.team'].browse(int(team_id)).exists() if team_id else self.env['crm.team']
        if not team:
            team = campaign.crm_modern_team_id
        members = team.crm_team_member_ids.filtered(lambda m: m.active and not m.assignment_optout).user_id if team else self.env['res.users']
        turn = iter(range(10 ** 9))

        existing = self.with_context(active_test=False).search_read(
            [('campaign_id', '=', campaign.id)], ['phone', 'email_from'])
        seen_phone = {self._crm_modern_phone_key(r['phone']) for r in existing if r['phone']} - {''}
        seen_email = {r['email_from'].strip().lower() for r in existing if r['email_from']}

        Tag = self.env['crm.tag']
        tag_cache = {}

        def tag_ids(raw):
            ids = []
            for name in re.split(r'[;,|]', raw or ''):
                name = name.strip()
                if not name:
                    continue
                key = name.lower()
                if key not in tag_cache:
                    tag = Tag.search([('name', '=ilike', escape_psql(name))], limit=1) or Tag.create({'name': name})
                    tag_cache[key] = tag.id
                ids.append(tag_cache[key])
            return [(6, 0, ids)] if ids else False

        Users = self.env['res.users']
        user_cache = {}

        # Salespeople limited to their own documents may not create leads owned by
        # someone else (standard CRM record rule), so their imports stay with them.
        own_only = not self.env.user.has_group('sales_team.group_sale_salesman_all_leads')

        def user_for(raw):
            raw = (raw or '').strip()
            if assign == 'me' or own_only:
                return self.env.user.id
            if assign == 'round_robin':
                return members[next(turn) % len(members)].id if members else False
            if assign != 'column' or not raw:
                return False
            if raw not in user_cache:
                user = Users.search([
                    ('share', '=', False),
                    '|', '|', ('name', '=ilike', escape_psql(raw)), ('login', '=ilike', escape_psql(raw)), ('email', '=ilike', escape_psql(raw)),
                ], limit=1)
                user_cache[raw] = user.id
            return user_cache[raw]

        stage_domain = ['|', ('team_ids', '=', False), ('team_ids', 'in', team.ids)] if team else []
        stages = self.env['crm.stage'].search(stage_domain)
        Source = self.env['utm.source']

        def number(value):
            value = re.sub(r'[^0-9.\-]', '', str(value or ''))
            try:
                return float(value) if value else 0.0
            except ValueError:
                return 0.0

        vals_list, skipped, invalid = [], 0, 0
        for row in rows:
            row = {k: (str(v).strip() if v is not None else '') for k, v in (row or {}).items()}
            title = row.get('name') or row.get('company') or row.get('contact')
            if not title:
                invalid += 1
                continue
            phone, email = row.get('phone', ''), row.get('email', '').lower()
            key = self._crm_modern_phone_key(phone)
            if (key and key in seen_phone) or (email and email in seen_email):
                skipped += 1
                continue
            if key:
                seen_phone.add(key)
            if email:
                seen_email.add(email)

            vals = {
                'type': kind,
                'name': title,
                'partner_name': row.get('company') or False,
                'contact_name': (row.get('contact') if kind == 'opportunity' else row.get('contact') or row.get('name')) or False,
                'email_from': row.get('email') or False,
                'phone': phone or False,
                'description': row.get('note') or False,
                'expected_revenue': number(row.get('expected_revenue')),
                'campaign_id': campaign.id,
                'team_id': team.id or False,
                'tag_ids': tag_ids(row.get('tags')),
            }
            user_id = user_for(row.get('salesperson'))
            if user_id:
                vals['user_id'] = user_id
            if row.get('source'):
                source = Source.search([('name', '=ilike', escape_psql(row['source']))], limit=1) or Source.create({'name': row['source']})
                vals['source_id'] = source.id
            if row.get('priority', '') in ('0', '1', '2', '3'):
                vals['priority'] = row['priority']
            if kind == 'opportunity':
                stage = row.get('stage') and stages.filtered(lambda s, n=row['stage'].lower(): s.name.lower() == n)[:1]
                if stage:
                    vals['stage_id'] = stage.id
                if row.get('probability'):
                    vals['probability'] = max(0.0, min(100.0, number(row['probability'])))
                if row.get('date_deadline'):
                    try:
                        vals['date_deadline'] = fields.Date.to_date(row['date_deadline'])
                    except ValueError:
                        pass
            vals_list.append(vals)

        records = self.create(vals_list) if vals_list else self.browse()
        return {'created': len(records), 'duplicates': skipped, 'invalid': invalid, 'ids': records.ids}
