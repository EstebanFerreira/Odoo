from odoo import http
from odoo.http import request


class GeotabMapController(http.Controller):

    @http.route('/geotab/map/data', type='json', auth='user')
    def get_vehicles_data(self):
        vehicles = request.env['fleet.vehicle'].search([
            ('geotab_id', '!=', False),
            ('geotab_latitude', '!=', 0),
            ('geotab_longitude', '!=', 0),
        ])

        result = []
        for v in vehicles:
            result.append({
                'id': v.id,
                'name': v.license_plate or v.name or f'Vehículo {v.id}',
                'lat': v.geotab_latitude,
                'lon': v.geotab_longitude,
                'speed': round(v.geotab_speed or 0, 1),
                'status': v.geotab_status or 'unknown',
                'driver': v.geotab_driver or '',
                'last_sync': (
                    v.geotab_last_sync.strftime('%H:%M:%S')
                    if v.geotab_last_sync else '--'
                ),
            })

        return result
