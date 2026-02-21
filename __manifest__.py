{
    'name': 'Geotab Fleet Sync',
    'version': '17.0.1.0.0',
    'category': 'Fleet',
    'summary': 'Sincronización en tiempo real de flota con Geotab',
    'author': 'Arteira',
    'depends': ['fleet', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'data/geotab_config_data.xml',
        'data/ir_cron_data.xml',
        'views/geotab_config_views.xml',
        'views/fleet_vehicle_views.xml',
        'views/vehicle_trip_views.xml',
        'views/map_view.xml',
        'views/menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'geotab_fleet_sync/static/lib/leaflet/leaflet.css',
            'geotab_fleet_sync/static/lib/leaflet/leaflet.js',
            'geotab_fleet_sync/static/src/xml/geotab_map_template.xml',
            'geotab_fleet_sync/static/src/js/geotab_map.js',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
