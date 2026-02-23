from odoo import http
from odoo.http import request
import json


class FleetMapController(http.Controller):

    @http.route('/geotab/fleet/positions', type='json', auth='user')
    def get_positions(self):
        vehicles = request.env['fleet.vehicle'].search([
            ('geotab_lat', '!=', 0),
            ('geotab_lon', '!=', 0),
        ])
        result = []
        for v in vehicles:
            result.append({
                'id': v.id,
                'name': v.display_name,
                'plate': v.license_plate or '',
                'lat': v.geotab_lat,
                'lon': v.geotab_lon,
                'speed': v.geotab_speed or 0,
                'status': v.geotab_status or 'unknown',
                'last_update': v.geotab_last_update.strftime('%d/%m/%Y %H:%M') if v.geotab_last_update else '',
                'odometer': v.odometer or 0,
                'driver': v.driver_id.name if v.driver_id else '',
            })
        return result

    @http.route('/geotab/sync/positions', type='json', auth='user')
    def sync_positions(self):
        config = request.env['geotab.config'].search([('active', '=', True)], limit=1)
        if not config:
            return {'error': 'No hay configuración de Geotab activa'}
        try:
            session = config._authenticate()
            request.env['geotab.sync'].sudo()._sync_positions(config, session)
            return {'success': True, 'message': 'Posiciones actualizadas'}
        except Exception as e:
            return {'error': str(e)}
