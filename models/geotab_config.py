import urllib.request
import json
import logging
from datetime import datetime, timedelta

from odoo import models, fields, api
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class GeotabConfig(models.Model):
    _name = 'geotab.config'
    _description = 'Configuración Geotab'
    _rec_name = 'database'

    server = fields.Char('Servidor', default='my.geotab.com', required=True)
    database = fields.Char('Base de datos', required=True)
    username = fields.Char('Usuario', required=True)
    password = fields.Char('Contraseña', required=True)
    last_sync = fields.Datetime('Última sincronización', readonly=True)
    sync_status = fields.Char('Estado', readonly=True)

    # ── Geotab API ────────────────────────────────────────────────────────────

    def _geo_call(self, method, params, session=None):
        if session:
            params['credentials'] = session
        payload = json.dumps({'method': method, 'params': params, 'id': 1}).encode()
        req = urllib.request.Request(
            f'https://{self.server}/apiv1',
            data=payload,
            headers={'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
        if 'error' in resp:
            raise Exception(resp['error']['message'])
        return resp.get('result', [])

    def _authenticate(self):
        auth = self._geo_call('Authenticate', {
            'database': self.database,
            'userName': self.username,
            'password': self.password,
        })
        return auth['credentials']

    # ── Abrir configuración (singleton) ───────────────────────────────────────

    @api.model
    def action_open_config(self):
        config = self.search([], limit=1)
        if not config:
            config = self.create({
                'server': 'my.geotab.com',
                'database': 'telefonica_feltrero',
                'username': 'info@arteira.es',
                'password': 'toniorkE1',
            })
        return {
            'type': 'ir.actions.act_window',
            'name': 'Configuración Geotab',
            'res_model': 'geotab.config',
            'res_id': config.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ── Acciones de botón ─────────────────────────────────────────────────────

    def action_test_connection(self):
        self.ensure_one()
        try:
            session = self._authenticate()
            self.sync_status = f"Conectado - sesión {session['sessionId'][:10]}..."
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'message': 'Conexión exitosa con Geotab',
                    'type': 'success',
                    'sticky': False,
                },
            }
        except Exception as e:
            self.sync_status = f"Error: {e}"
            raise UserError(f"Error de conexión con Geotab:\n{e}")

    def action_sync_now(self):
        self.ensure_one()
        try:
            session = self._authenticate()
            self._sync_vehicles(session)
            self._sync_positions(session)
            self.write({
                'last_sync': fields.Datetime.now(),
                'sync_status': 'Sincronización completada correctamente',
            })
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'message': 'Sincronización completada',
                    'type': 'success',
                    'sticky': False,
                },
            }
        except Exception as e:
            self.sync_status = f"Error: {e}"
            raise UserError(f"Error en sincronización:\n{e}")

    # ── Lógica de sincronización ───────────────────────────────────────────────

    def _sync_vehicles(self, session):
        devices = self._geo_call('Get', {
            'typeName': 'Device',
            'search': {'activeFrom': '1986-01-01T00:00:00.000Z'},
        }, session)

        FleetVehicle = self.env['fleet.vehicle']
        model = self._get_or_create_model()
        synced = 0

        for device in devices:
            if not isinstance(device, dict):
                continue
            if device.get('id', 'b0') == 'b0':
                continue
            plate = (device.get('licensePlate') or device.get('name') or '').strip()
            if not plate:
                continue

            vals = {
                'geotab_id': device['id'],
                'license_plate': plate,
                'model_id': model.id,
            }

            existing = FleetVehicle.search([('geotab_id', '=', device['id'])], limit=1)
            if existing:
                existing.write(vals)
            else:
                by_plate = FleetVehicle.search([('license_plate', '=', plate)], limit=1)
                if by_plate:
                    by_plate.write({'geotab_id': device['id']})
                else:
                    FleetVehicle.create(vals)
            synced += 1

        _logger.info("Geotab: %d vehículos sincronizados", synced)

    def _get_or_create_model(self):
        Brand = self.env['fleet.vehicle.model.brand']
        brand = Brand.search([('name', '=', 'Geotab')], limit=1)
        if not brand:
            brand = Brand.create({'name': 'Geotab'})
        VehicleModel = self.env['fleet.vehicle.model']
        model = VehicleModel.search(
            [('name', '=', 'Geotab'), ('brand_id', '=', brand.id)], limit=1
        )
        if not model:
            model = VehicleModel.create({'name': 'Geotab', 'brand_id': brand.id})
        return model

    def _sync_positions(self, session):
        status_list = self._geo_call('Get', {'typeName': 'DeviceStatusInfo'}, session)
        FleetVehicle = self.env['fleet.vehicle']
        updated = 0

        for status in status_list:
            if not isinstance(status, dict):
                continue
            # Geotab puede devolver 'device' como dict {id:...} o directamente como string
            device_raw = status.get('device') or {}
            if isinstance(device_raw, dict):
                device_id = device_raw.get('id')
            else:
                device_id = str(device_raw)
            if not device_id:
                continue
            vehicle = FleetVehicle.search([('geotab_id', '=', device_id)], limit=1)
            if not vehicle:
                continue

            lat = status.get('latitude') or 0.0
            lon = status.get('longitude') or 0.0
            speed = status.get('speed') or 0.0

            # Igual con 'driver': puede ser dict o string
            driver_raw = status.get('driver') or {}
            driver_name = ''
            if isinstance(driver_raw, dict):
                driver_id = driver_raw.get('id', 'UnknownDriverId')
                if driver_id != 'UnknownDriverId':
                    first = (driver_raw.get('firstName') or '').strip()
                    last = (driver_raw.get('lastName') or '').strip()
                    driver_name = f"{first} {last}".strip()

            vehicle.write({
                'geotab_latitude': lat,
                'geotab_longitude': lon,
                'geotab_speed': speed,
                'geotab_status': 'moving' if speed > 2 else 'stopped',
                'geotab_driver': driver_name,
                'geotab_last_sync': fields.Datetime.now(),
            })
            updated += 1

        _logger.info("Geotab: %d posiciones actualizadas", updated)

    # ── Odómetros ─────────────────────────────────────────────────────────────

    def _sync_odometers(self, session):
        """Obtiene el último odómetro de cada vehículo desde Geotab y lo registra en Odoo."""
        from_date = (datetime.utcnow() - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M:%S.000Z')

        odometer_data = self._geo_call('Get', {
            'typeName': 'StatusData',
            'search': {
                'diagnosticSearch': {'id': 'DiagnosticOdometerId'},
                'fromDate': from_date,
            },
        }, session)

        # Quedarse solo con el registro más reciente por vehículo
        latest = {}
        for record in odometer_data:
            if not isinstance(record, dict):
                continue
            device_raw = record.get('device') or {}
            device_id = device_raw.get('id') if isinstance(device_raw, dict) else str(device_raw)
            if not device_id:
                continue
            date_str = record.get('dateTime', '')
            value = record.get('data') or 0
            if device_id not in latest or date_str > latest[device_id]['dateTime']:
                latest[device_id] = {'value': value, 'dateTime': date_str}

        FleetVehicle = self.env['fleet.vehicle']
        Odometer = self.env['fleet.vehicle.odometer']
        today = fields.Date.today()
        updated = 0

        for device_id, data in latest.items():
            vehicle = FleetVehicle.search([('geotab_id', '=', device_id)], limit=1)
            if not vehicle:
                continue

            km = round((data['value'] or 0) / 1000.0, 1)  # metros → km
            if km <= 0:
                continue

            # Actualizar campo rápido en el vehículo
            vehicle.write({'geotab_odometer_km': km})

            # Crear registro de odómetro si no existe ya uno hoy
            existing = Odometer.search([
                ('vehicle_id', '=', vehicle.id),
                ('date', '=', today),
            ], limit=1)
            if not existing:
                Odometer.create({
                    'vehicle_id': vehicle.id,
                    'value': km,
                    'date': today,
                })
            updated += 1

        _logger.info("Geotab: %d odómetros actualizados", updated)

    # ── Tareas programadas (cron) ──────────────────────────────────────────────

    @api.model
    def cron_sync(self):
        config = self.search([], limit=1)
        if not config:
            _logger.warning("Geotab: sin configuración, se omite cron")
            return
        try:
            session = config._authenticate()
            config._sync_vehicles(session)
            config._sync_positions(session)
            config.write({
                'last_sync': fields.Datetime.now(),
                'sync_status': 'Cron OK',
            })
        except Exception as e:
            _logger.error("Geotab cron error: %s", e)
            config.write({'sync_status': f"Cron error: {e}"})

    @api.model
    def cron_sync_odometers(self):
        config = self.search([], limit=1)
        if not config:
            _logger.warning("Geotab: sin configuración, se omite cron odómetros")
            return
        try:
            session = config._authenticate()
            config._sync_odometers(session)
        except Exception as e:
            _logger.error("Geotab cron odómetros error: %s", e)
