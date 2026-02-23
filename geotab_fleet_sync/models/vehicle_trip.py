from odoo import models, fields


class GeotabVehicleTrip(models.Model):
    _name = 'geotab.vehicle.trip'
    _description = 'Historial de viajes Geotab'
    _order = 'start_datetime desc'
    _rec_name = 'start_address'

    vehicle_id = fields.Many2one(
        'fleet.vehicle', string='Vehículo',
        required=True, ondelete='cascade', index=True,
    )
    date = fields.Date('Fecha', required=True, index=True)
    start_datetime = fields.Datetime('Hora salida')
    stop_datetime = fields.Datetime('Hora llegada')
    duration_minutes = fields.Integer('Duración viaje (min)')
    distance_km = fields.Float('Distancia (km)', digits=(10, 2))
    start_address = fields.Char('Punto de salida')
    stop_address = fields.Char('Punto de parada')
    stop_duration_minutes = fields.Integer('Tiempo parada (min)')
    start_lat = fields.Float(digits=(10, 6))
    start_lon = fields.Float(digits=(10, 6))
    stop_lat = fields.Float(digits=(10, 6))
    stop_lon = fields.Float(digits=(10, 6))
