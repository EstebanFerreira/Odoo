import urllib.request
import json
import logging
import time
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

    # ── Viajes ────────────────────────────────────────────────────────────────

    def _parse_duration_minutes(self, duration_str):
        """Convierte TimeSpan de Geotab ('HH:MM:SS.fff') a minutos enteros."""
        if not duration_str:
            return 0
        if isinstance(duration_str, (int, float)):
            return int(duration_str / 60)
        try:
            parts = str(duration_str).split(':')
            if len(parts) >= 3:
                hours = int(parts[0])
                minutes = int(parts[1])
                secs = int(float(str(parts[2]).split('.')[0]))
                return hours * 60 + minutes + secs // 60
        except Exception:
            pass
        return 0

    def _reverse_geocode(self, lat, lon, cache):
        """Convierte coordenadas a dirección usando Nominatim (OpenStreetMap)."""
        if not lat or not lon:
            return ''
        key = (round(lat, 3), round(lon, 3))
        if key in cache:
            return cache[key]
        result = f'{lat:.4f}, {lon:.4f}'
        try:
            url = (
                f'https://nominatim.openstreetmap.org/reverse'
                f'?lat={lat}&lon={lon}&format=json&accept-language=es'
            )
            req = urllib.request.Request(
                url, headers={'User-Agent': 'Arteira-Odoo/1.0 admin@arteira.es'}
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
            addr = data.get('address', {})
            parts = []
            for field in ['road', 'pedestrian', 'suburb', 'quarter', 'village', 'town', 'city']:
                val = addr.get(field)
                if val and val not in parts:
                    parts.append(val)
                if len(parts) == 2:
                    break
            result = ', '.join(parts) or data.get('display_name', result)[:120]
        except Exception as e:
            _logger.debug('Geocoding error (%s, %s): %s', lat, lon, e)
        finally:
            time.sleep(1)  # Nominatim: máx 1 petición/segundo
        cache[key] = result
        return result

    def _sync_trips(self, session):
        """Sincroniza los viajes de hoy para todos los vehículos.

        Estructura real del Trip de Geotab:
          - start / stop      → datetime ISO (salida/llegada)
          - stopPoint         → {x: lon, y: lat} coordenadas de llegada
          - stopDuration      → "HH:MM:SS" tiempo parado al final
          - distance          → km (ya en km, no metros)
          - drivingDuration   → "HH:MM:SS" duración del trayecto
          El punto de salida de un viaje = stopPoint del viaje anterior.
        """
        today = datetime.utcnow().date()
        from_date = f'{today}T00:00:00.000Z'
        to_date = f'{today}T23:59:59.000Z'

        FleetVehicle = self.env['fleet.vehicle']
        Trip = self.env['geotab.vehicle.trip']
        vehicles = FleetVehicle.search([('geotab_id', '!=', False)])
        geocode_cache = {}
        total = 0

        def parse_dt(s):
            if not s:
                return False
            return s.replace('Z', '').replace('T', ' ')[:19]

        def get_coords(point):
            if isinstance(point, dict):
                return point.get('y', 0), point.get('x', 0)
            return 0, 0

        for vehicle in vehicles:
            try:
                trips_data = self._geo_call('Get', {
                    'typeName': 'Trip',
                    'search': {
                        'deviceSearch': {'id': vehicle.geotab_id},
                        'fromDate': from_date,
                        'toDate': to_date,
                    },
                }, session)
            except Exception as e:
                _logger.warning('Geotab trips error %s: %s', vehicle.license_plate, e)
                continue

            if not trips_data or not isinstance(trips_data, list):
                continue

            # Ordenar por fecha de salida para encadenar puntos de inicio
            valid_trips = [t for t in trips_data if isinstance(t, dict) and t.get('start')]
            valid_trips.sort(key=lambda t: t.get('start', ''))

            prev_stop_point = None  # stopPoint del viaje anterior = inicio del siguiente

            for trip in valid_trips:
                # Filtro: parada final > 5 minutos
                stop_dur_min = self._parse_duration_minutes(trip.get('stopDuration'))
                if stop_dur_min < 5:
                    prev_stop_point = trip.get('stopPoint')
                    continue

                start_str = trip.get('start', '')
                stop_str = trip.get('stop', '')
                if not start_str:
                    continue

                start_dt = parse_dt(start_str)

                # Evitar duplicados
                if Trip.search([
                    ('vehicle_id', '=', vehicle.id),
                    ('start_datetime', '=', start_dt),
                ], limit=1):
                    prev_stop_point = trip.get('stopPoint')
                    continue

                # Coordenadas: salida = stopPoint del viaje anterior
                start_lat, start_lon = get_coords(prev_stop_point) if prev_stop_point else (0, 0)
                stop_lat, stop_lon = get_coords(trip.get('stopPoint'))

                # Distancia (ya en km) y duración
                distance_km = round(trip.get('distance') or 0, 2)
                duration_min = self._parse_duration_minutes(trip.get('drivingDuration'))

                # Geocoding con caché y rate limit
                start_address = self._reverse_geocode(start_lat, start_lon, geocode_cache) if start_lat else ''
                stop_address = self._reverse_geocode(stop_lat, stop_lon, geocode_cache) if stop_lat else ''

                Trip.create({
                    'vehicle_id': vehicle.id,
                    'date': today,
                    'start_datetime': start_dt,
                    'stop_datetime': parse_dt(stop_str),
                    'duration_minutes': duration_min,
                    'distance_km': distance_km,
                    'start_address': start_address,
                    'stop_address': stop_address,
                    'stop_duration_minutes': stop_dur_min,
                    'start_lat': start_lat,
                    'start_lon': start_lon,
                    'stop_lat': stop_lat,
                    'stop_lon': stop_lon,
                })
                total += 1
                prev_stop_point = trip.get('stopPoint')

        _logger.info('Geotab: %d viajes sincronizados', total)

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
            config._sync_trips(session)
        except Exception as e:
            _logger.error("Geotab cron odómetros/viajes error: %s", e)
