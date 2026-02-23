/** @odoo-module **/
import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadJS, loadCSS } from "@web/core/assets";

class FleetMapDashboard extends Component {
    static template = "geotab_fleet_sync.FleetMapDashboard";

    setup() {
        this.rpc = useService("rpc");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            syncing: false,
            vehicleCount: 0,
            movingCount: 0,
            stoppedCount: 0,
            selectedVehicle: null,
        });
        this.map = null;
        this.markers = {};

        onMounted(async () => {
            await loadCSS("https://unpkg.com/leaflet@1.9.4/dist/leaflet.css");
            await loadJS("https://unpkg.com/leaflet@1.9.4/dist/leaflet.js");
            this._initMap();
            await this._loadPositions();
        });

        onWillUnmount(() => {
            if (this.map) {
                this.map.remove();
            }
        });
    }

    _initMap() {
        this.map = window.L.map("fleet-map-container").setView([40.4168, -3.7038], 6);
        window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
            maxZoom: 19,
        }).addTo(this.map);
    }

    _getMarkerColor(status) {
        if (status === "moving") return "#22c55e";
        if (status === "stopped") return "#ef4444";
        return "#94a3b8";
    }

    _createMarkerIcon(status) {
        const color = this._getMarkerColor(status);
        const svg = `
            <svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
                <circle cx="16" cy="16" r="10" fill="${color}" stroke="white" stroke-width="2"/>
                <text x="16" y="20" text-anchor="middle" font-size="12" fill="white">🚗</text>
            </svg>`;
        return window.L.divIcon({
            html: `<div style="background:${color};width:28px;height:28px;border-radius:50%;border:3px solid white;box-shadow:0 2px 6px rgba(0,0,0,0.4);display:flex;align-items:center;justify-content:center;font-size:14px;">🚗</div>`,
            className: "",
            iconSize: [28, 28],
            iconAnchor: [14, 14],
        });
    }

    async _loadPositions() {
        this.state.loading = true;
        try {
            const vehicles = await this.rpc("/geotab/fleet/positions", {});
            this._updateMarkers(vehicles);
            this.state.vehicleCount = vehicles.length;
            this.state.movingCount = vehicles.filter(v => v.status === "moving").length;
            this.state.stoppedCount = vehicles.filter(v => v.status === "stopped").length;
        } catch (e) {
            this.notification.add("Error cargando posiciones: " + e.message, { type: "danger" });
        }
        this.state.loading = false;
    }

    _updateMarkers(vehicles) {
        // Eliminar marcadores viejos
        Object.values(this.markers).forEach(m => m.remove());
        this.markers = {};

        const bounds = [];
        vehicles.forEach(v => {
            if (!v.lat || !v.lon) return;
            const icon = this._createMarkerIcon(v.status);
            const marker = window.L.marker([v.lat, v.lon], { icon })
                .addTo(this.map)
                .bindPopup(this._buildPopup(v));

            marker.on("click", () => {
                this.state.selectedVehicle = v;
            });

            this.markers[v.id] = marker;
            bounds.push([v.lat, v.lon]);
        });

        if (bounds.length > 0) {
            this.map.fitBounds(bounds, { padding: [30, 30] });
        }
    }

    _buildPopup(v) {
        const statusLabel = v.status === "moving" ? "🟢 En movimiento" : v.status === "stopped" ? "🔴 Parado" : "⚪ Desconocido";
        return `
            <div style="min-width:200px;font-family:sans-serif;">
                <h4 style="margin:0 0 8px;color:#1d4ed8;">${v.plate}</h4>
                <b>${v.name}</b><br/>
                <span>${statusLabel}</span><br/>
                ${v.speed > 0 ? `<span>🚀 ${Math.round(v.speed)} km/h</span><br/>` : ""}
                ${v.odometer > 0 ? `<span>📏 ${Math.round(v.odometer).toLocaleString()} km</span><br/>` : ""}
                ${v.driver ? `<span>👤 ${v.driver}</span><br/>` : ""}
                ${v.last_update ? `<small>🕐 ${v.last_update}</small>` : ""}
            </div>`;
    }

    async onSyncPositions() {
        this.state.syncing = true;
        try {
            const result = await this.rpc("/geotab/sync/positions", {});
            if (result.error) {
                this.notification.add(result.error, { type: "danger" });
            } else {
                await this._loadPositions();
                this.notification.add("Posiciones actualizadas", { type: "success" });
            }
        } catch (e) {
            this.notification.add("Error: " + e.message, { type: "danger" });
        }
        this.state.syncing = false;
    }

    onOpenVehicle(vehicleId) {
        this.env.services.action.doAction({
            type: "ir.actions.act_window",
            res_model: "fleet.vehicle",
            res_id: vehicleId,
            views: [[false, "form"]],
        });
    }
}

registry.category("actions").add("geotab_fleet_map", FleetMapDashboard);
