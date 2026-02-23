/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useState, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class GeotabMapView extends Component {
    static template = "geotab_fleet_sync.MapView";

    setup() {
        this.rpc = useService("rpc");
        this.state = useState({
            vehicleCount: 0,
            moving: 0,
            stopped: 0,
            lastUpdate: "Cargando...",
        });
        this.mapRef = useRef("mapContainer");
        this.leafletMap = null;
        this.markers = {};
        this.refreshInterval = null;

        onMounted(async () => {
            this._initMap();
            await this._loadVehicles();
            this.refreshInterval = setInterval(
                () => this._loadVehicles(),
                15000
            );
        });

        onWillUnmount(() => {
            if (this.refreshInterval) {
                clearInterval(this.refreshInterval);
                this.refreshInterval = null;
            }
            if (this.leafletMap) {
                this.leafletMap.remove();
                this.leafletMap = null;
            }
        });
    }

    _initMap() {
        const L = window.L;
        if (!L) {
            console.error("Geotab: Leaflet.js no encontrado");
            return;
        }
        const mapEl = this.mapRef.el;
        if (!mapEl) {
            console.error("Geotab: elemento del mapa no encontrado");
            return;
        }

        // Centrado en España
        this.leafletMap = L.map(mapEl).setView([40.4168, -3.7038], 6);

        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution:
                '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
            maxZoom: 19,
        }).addTo(this.leafletMap);
    }

    async _loadVehicles() {
        try {
            const vehicles = await this.rpc("/geotab/map/data", {});
            this._updateMarkers(vehicles);

            const now = new Date();
            this.state.lastUpdate = now.toLocaleTimeString("es-ES");
            this.state.vehicleCount = vehicles.length;
            this.state.moving = vehicles.filter(
                (v) => v.status === "moving"
            ).length;
            this.state.stopped = vehicles.filter(
                (v) => v.status === "stopped"
            ).length;
        } catch (e) {
            console.error("Geotab map: error cargando vehiculos", e);
        }
    }

    _updateMarkers(vehicles) {
        const L = window.L;
        if (!L || !this.leafletMap) return;

        const seen = new Set();

        for (const v of vehicles) {
            seen.add(v.id);

            const isMoving = v.status === "moving";
            const color = isMoving ? "#198754" : "#dc3545";
            const size = isMoving ? 14 : 12;

            const icon = L.divIcon({
                className: "",
                html: `<div style="
                    background:${color};
                    border: 2px solid #fff;
                    border-radius: 50%;
                    width: ${size}px;
                    height: ${size}px;
                    box-shadow: 0 1px 5px rgba(0,0,0,0.5);
                "></div>`,
                iconSize: [size, size],
                iconAnchor: [size / 2, size / 2],
            });

            const estadoTexto = isMoving ? "En marcha" : "Parado";
            const conductorLine = v.driver
                ? `<tr><td><b>Conductor</b></td><td>${v.driver}</td></tr>`
                : "";

            const syncTime = v.last_sync
                ? new Date(v.last_sync).toLocaleTimeString('es-ES')
                : '--';

            const popupHtml = `
                <div style="font-size:13px; min-width:160px;">
                    <div style="font-weight:700; font-size:14px; margin-bottom:6px;">
                        ${v.name}
                    </div>
                    <table style="border-collapse:collapse; width:100%;">
                        <tr>
                            <td><b>Estado</b></td>
                            <td style="color:${color};">${estadoTexto}</td>
                        </tr>
                        <tr>
                            <td><b>Velocidad</b></td>
                            <td>${v.speed} km/h</td>
                        </tr>
                        ${conductorLine}
                        <tr>
                            <td><b>Sync</b></td>
                            <td style="color:#888;">${syncTime}</td>
                        </tr>
                    </table>
                </div>
            `;

            if (this.markers[v.id]) {
                this.markers[v.id]
                    .setLatLng([v.lat, v.lon])
                    .setIcon(icon)
                    .setPopupContent(popupHtml);
            } else {
                this.markers[v.id] = L.marker([v.lat, v.lon], { icon })
                    .addTo(this.leafletMap)
                    .bindPopup(popupHtml);
            }
        }

        // Eliminar marcadores de vehículos que ya no aparecen
        for (const id in this.markers) {
            if (!seen.has(Number(id))) {
                this.leafletMap.removeLayer(this.markers[id]);
                delete this.markers[id];
            }
        }
    }
}

registry.category("actions").add("geotab_map_action", GeotabMapView);
