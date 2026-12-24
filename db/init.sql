-- Group 3: Smart Agriculture and Irrigation
-- MySQL Database Initialization Script (live mqtt.digi2t.uz schema)

CREATE DATABASE IF NOT EXISTS smart_agriculture
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE smart_agriculture;

CREATE TABLE IF NOT EXISTS telemetry_readings (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    topic VARCHAR(128) NOT NULL,
    device_id VARCHAR(32) NOT NULL,
    recorded_at DATETIME(3) NOT NULL,
    received_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    run_id VARCHAR(64) NOT NULL,
    sequence INT NOT NULL,
    synthetic BOOLEAN NOT NULL DEFAULT TRUE,

    -- 12 Group-3 Smart Agriculture telemetry fields
    soil_moisture_percent DOUBLE NOT NULL,
    air_temperature_c DOUBLE NOT NULL,
    humidity_percent DOUBLE NOT NULL,
    soil_temperature_c DOUBLE NOT NULL,
    soil_ph DOUBLE NOT NULL,
    light_lux DOUBLE NOT NULL,
    tank_level_percent DOUBLE NOT NULL,
    flow_l_min DOUBLE NOT NULL,
    rainfall_mm_h DOUBLE NOT NULL,
    wind_speed_m_s DOUBLE NOT NULL,
    irrigation_active BOOLEAN NOT NULL,
    soil_ec_ms_cm DOUBLE NOT NULL,

    -- Prevent duplicate records on MQTT re-delivery
    UNIQUE KEY uq_telemetry_dedup (topic, run_id, sequence),
    INDEX idx_telemetry_device_time (device_id, recorded_at),
    INDEX idx_telemetry_recorded_at (recorded_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS alert_events (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    device_id VARCHAR(32) NOT NULL,
    topic VARCHAR(128) NOT NULL,
    run_id VARCHAR(64) NOT NULL,
    sequence INT NOT NULL,
    event_type VARCHAR(32) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    metric_name VARCHAR(64) NOT NULL,
    metric_value DOUBLE NOT NULL,
    threshold_value DOUBLE NOT NULL,
    message VARCHAR(255) NOT NULL,
    recorded_at DATETIME(3) NOT NULL,
    created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),

    UNIQUE KEY uq_alert_dedup (topic, run_id, sequence, event_type),
    INDEX idx_alerts_device_time (device_id, recorded_at),
    INDEX idx_alerts_type_time (event_type, recorded_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
