from odoo import models, fields


class FleetVehicle(models.Model):
    _inherit = 'fleet.vehicle'

    geotab_id = fields.Char('ID Geotab', readonly=True, index=True)
    geotab_latitude = fields.Float('Latitud', digits=(10, 6), readonly=True)
    geotab_longitude = fields.Float('Longitud', digits=(10, 6), readonly=True)
    geotab_speed = fields.Float('Velocidad (km/h)', readonly=True)
    geotab_status = fields.Selection([
        ('moving', 'En marcha'),
        ('stopped', 'Parado'),
        ('unknown', 'Desconocido'),
    ], string='Estado Geotab', readonly=True, default='unknown')
    geotab_driver = fields.Char('Conductor Geotab', readonly=True)
    geotab_last_sync = fields.Datetime('Última sync Geotab', readonly=True)
    geotab_odometer_km = fields.Float('Odómetro Geotab (km)', readonly=True)
    trip_ids = fields.One2many('geotab.vehicle.trip', 'vehicle_id', string='Viajes Geotab')
