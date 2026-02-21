from odoo import models, fields, api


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
    trip_count = fields.Integer(compute='_compute_trip_count', string='Viajes')

    def _compute_trip_count(self):
        Trip = self.env['geotab.vehicle.trip']
        for vehicle in self:
            vehicle.trip_count = Trip.search_count([('vehicle_id', '=', vehicle.id)])

    def action_view_trips(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Viajes - {self.license_plate}',
            'res_model': 'geotab.vehicle.trip',
            'view_mode': 'list,form',
            'domain': [('vehicle_id', '=', self.id)],
            'context': {'default_vehicle_id': self.id},
        }
