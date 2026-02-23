from odoo import models, fields, api
from datetime import datetime
import re


BRAND_MAP = {
    'renault': 'Renault', 'master': 'Renault', 'trafic': 'Renault', 'kangoo': 'Renault',
    'dacia': 'Dacia', 'logan': 'Dacia', 'sandero': 'Dacia', 'jogger': 'Dacia',
    'dokker': 'Dacia', 'bayon': 'Dacia', 'bayón': 'Dacia',
    'peugeot': 'Peugeot', 'boxer': 'Peugeot', 'expert': 'Peugeot', 'partner': 'Peugeot',
    'citroën': 'Citroën', 'citroen': 'Citroën', 'jumpy': 'Citroën', 'jumper': 'Citroën',
    'mercedes': 'Mercedes', 'sprinter': 'Mercedes',
    'man': 'MAN', 'iveco': 'Iveco',
    'volkswagen': 'Volkswagen', 'crafter': 'Volkswagen', 'caddy': 'Volkswagen',
    'ford': 'Ford', 'volvo': 'Volvo', 'toyota': 'Toyota', 'yaris': 'Toyota',
}


def parse_name(name):
    parts = name.strip().split()
    brand = 'Otro'
    model_str = name.strip()
    brand_idx = None
    for i, p in enumerate(parts):
        key = p.lower().rstrip('s')
        if key in BRAND_MAP:
            brand = BRAND_MAP[key]
            brand_idx = i
            break
        if p.lower() in BRAND_MAP:
            brand = BRAND_MAP[p.lower()]
            brand_idx = i
            break
    if brand_idx is not None:
        plate_parts = parts[:brand_idx][:3]
        model_parts = parts[brand_idx:brand_idx + 3]
        plate = ' '.join(plate_parts)
        model_str = ' '.join(model_parts)
    else:
        plate = ' '.join(parts[:2])
        model_str = ' '.join(parts[2:3]) if len(parts) > 2 else name[:20]
    return plate or name[:20], brand, model_str or name[:30]


class GeotabSync(models.Model):
    _name = 'geotab.sync'
    _description = 'Sincronización Geotab'

    def _get_config(self):
        return self.env['geotab.config'].search([('active', '=', True)], limit=1)

    def run_sync(self):
        config = self._get_config()
        if not config:
            return
        session = config._authenticate()
        self._sync_vehicles(config, session)
        self._sync_odometers(config, session)
        self._sync_positions(config, session)
        self._sync_trips(config, session)
        config.write({'last_sync': datetime.now()})

    def _get_or_create_brand(self, name):
        Brand = self.env['fleet.vehicle.model.brand']
        brand = Brand.search([('name', '=', name)], limit=1)
        return brand if brand else Brand.create({'name': name})

    def _get_or_create_model(self, name, brand_id):
        Model = self.env['fleet.vehicle.model']
        model = Model.search([('name', '=', name), ('brand_id', '=', brand_id)], limit=1)
        return model if model else Model.create({'name': name, 'brand_id': brand_id})

    def _sync_vehicles(self, config, session):
        devices = config._geotab_call('Get', {'typeName': 'Device'}, session)
        Vehicle = self.env['fleet.vehicle']
        for dev in devices:
            geo_id = dev.get('id', '')
            name = dev.get('name', '').strip()
            serial = dev.get('serialNumber', '')
            if not name:
                continue
            plate, brand_name, model_name = parse_name(name)
            brand = self._get_or_create_brand(brand_name)
            model = self._get_or_create_model(model_name, brand.id)

            vehicle = Vehicle.search([('geotab_id', '=', geo_id)], limit=1)
            if not vehicle:
                vehicle = Vehicle.search([('license_plate', '=', plate)], limit=1)

            vals = {
                'license_plate': plate,
                'model_id': model.id,
                'geotab_id': geo_id,
                'vin_sn': serial or '',
            }
            if vehicle:
                vehicle.write(vals)
            else:
                Vehicle.create(vals)

    def _sync_odometers(self, config, session):
        status_data = config._geotab_call('Get', {
            'typeName': 'StatusData',
            'search': {'diagnosticSearch': {'id': 'DiagnosticOdometerId'}}
        }, session)
        Vehicle = self.env['fleet.vehicle']
        Odometer = self.env['fleet.vehicle.odometer']
        for sd in status_data:
            geo_id = sd.get('device', {}).get('id', '')
            vehicle = Vehicle.search([('geotab_id', '=', geo_id)], limit=1)
            if not vehicle:
                continue
            val_km = round((sd.get('data', 0) or 0) / 1000.0, 1)
            date_str = sd.get('dateTime', '')[:10]
            if val_km > 0:
                existing = Odometer.search([
                    ('vehicle_id', '=', vehicle.id),
                    ('value', '=', val_km)
                ], limit=1)
                if not existing:
                    Odometer.create({
                        'vehicle_id': vehicle.id,
                        'value': val_km,
                        'date': date_str or datetime.now().strftime('%Y-%m-%d'),
                        'unit': 'kilometers',
                    })

    def _sync_positions(self, config, session):
        """Actualiza posiciones GPS actuales de todos los vehículos"""
        status_info = config._geotab_call('Get', {'typeName': 'DeviceStatusInfo'}, session)
        Vehicle = self.env['fleet.vehicle']
        for info in status_info:
            geo_id = info.get('device', {}).get('id', '')
            vehicle = Vehicle.search([('geotab_id', '=', geo_id)], limit=1)
            if not vehicle:
                continue
            lat = info.get('latitude', 0)
            lon = info.get('longitude', 0)
            speed = info.get('speed', 0)
            dt = info.get('dateTime', '')
            is_moving = speed > 2 if speed else False
            vehicle.write({
                'geotab_lat': lat,
                'geotab_lon': lon,
                'geotab_speed': speed or 0,
                'geotab_last_update': dt[:19].replace('T', ' ') if dt else False,
                'geotab_status': 'moving' if is_moving else 'stopped',
            })

    def _sync_trips(self, config, session):
        trips = config._geotab_call('Get', {
            'typeName': 'Trip',
            'search': {'fromDate': '2025-12-01T00:00:00.000Z'},
            'resultsLimit': 500
        }, session)
        Vehicle = self.env['fleet.vehicle']
        ServiceLog = self.env['fleet.vehicle.log.services']
        ServiceType = self.env['fleet.service.type']

        tag = ServiceType.search([('name', '=', 'Viaje Geotab')], limit=1)
        if not tag:
            tag = ServiceType.create({'name': 'Viaje Geotab', 'category': 'service'})

        for trip in trips:
            geo_id = trip.get('device', {}).get('id', '')
            vehicle = Vehicle.search([('geotab_id', '=', geo_id)], limit=1)
            if not vehicle:
                continue
            start = trip.get('start', '')
            stop = trip.get('stop', '')
            dist = round((trip.get('distance', 0) or 0) / 1000.0, 1)
            date_str = start[:10] if start else datetime.now().strftime('%Y-%m-%d')
            existing = ServiceLog.search([
                ('vehicle_id', '=', vehicle.id),
                ('date', '=', date_str),
                ('service_type_id', '=', tag.id),
                ('notes', 'like', start[:19] if start else ''),
            ], limit=1)
            if not existing:
                ServiceLog.create({
                    'vehicle_id': vehicle.id,
                    'date': date_str,
                    'service_type_id': tag.id,
                    'amount': 0.0,
                    'notes': f'Inicio: {start}\nFin: {stop}\nDistancia: {dist} km',
                })

    def action_run_sync(self):
        self.run_sync()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Sincronización completada',
                'message': 'Datos de Geotab actualizados correctamente.',
                'type': 'success',
            }
        }
