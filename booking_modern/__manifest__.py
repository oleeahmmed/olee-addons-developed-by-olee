{
    'name': 'Modern Booking',
    'summary': 'Share a link, let people book a free time in your calendar — in the Modern Theme look',
    'description': """
Modern Booking gives every user a public booking page on top of Odoo's own calendar.

* Booking page per host (/book/<host>) with meeting types: length (or several lengths to choose),
  place, questions, buffers, minimum notice, booking window, daily / weekly / monthly limits, seats.
* Availability plans with weekly hours, date overrides and their own timezone. Times already busy
  in the Odoo calendar are never offered; visitors see the hours in their own timezone.
* Confirm by hand or automatically; guests cancel or reschedule from a private link.
* Each confirmed booking is an Odoo calendar meeting: move it or delete it there and the booking follows.
* Emails to guest and host with an .ics file, reminders, signed webhooks, website embed (inline / pop-up).
    """,
    'version': '19.0.1.0.3',
    'category': 'Productivity/Calendar',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'calendar', 'mail', 'contacts'],
    'data': [
        'security/booking_security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'data/mail_templates.xml',
        'views/booking_views.xml',
        'views/booking_actions.xml',
        'views/booking_menus.xml',
        'views/public_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'booking_modern/static/src/js/pages/**/*',
            'booking_modern/static/src/js/sidebar/**/*',
        ],
        # the public page is a small bundle of its own: fast to open, safe inside an iframe
        'booking_modern.assets_public': [
            'modern_theme/static/src/scss/mt_maps.scss',
            'modern_theme/static/src/scss/fonts.scss',
            'modern_theme/static/src/scss/tokens.scss',
            'modern_theme/static/src/scss/apps/booking_public.scss',
            'booking_modern/static/src/js/public/booker.js',
        ],
    },
    'installable': True,
    'application': True,
}
