-- College IRMS schema for MySQL 8.0+ / MariaDB 10.6+.
-- The application uses SQLAlchemy and can create the same tables with `flask --app wsgi init-db`.
CREATE DATABASE IF NOT EXISTS irms CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE irms;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(120) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'faculty', 'student') NOT NULL DEFAULT 'student',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX ix_users_email (email)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS resources (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    resource_type VARCHAR(50) NOT NULL,
    location VARCHAR(100) NOT NULL,
    capacity INT NOT NULL DEFAULT 1,
    status ENUM('available', 'busy', 'maintenance', 'damaged', 'lost') NOT NULL DEFAULT 'available',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_resources_capacity CHECK (capacity > 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bookings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    resource_id INT NOT NULL,
    booking_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    priority TINYINT NOT NULL DEFAULT 3,
    status ENUM('pending', 'approved', 'rejected', 'cancelled') NOT NULL DEFAULT 'pending',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at DATETIME NULL,
    review_note VARCHAR(255) NULL,
    CONSTRAINT fk_bookings_user FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT fk_bookings_resource FOREIGN KEY (resource_id) REFERENCES resources(id) ON DELETE CASCADE,
    CONSTRAINT ck_bookings_time CHECK (end_time > start_time),
    CONSTRAINT ck_bookings_priority CHECK (priority BETWEEN 1 AND 5),
    INDEX ix_bookings_resource_date_status (resource_id, booking_date, status),
    INDEX ix_bookings_user_status (user_id, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS maintenance (
    id INT AUTO_INCREMENT PRIMARY KEY,
    resource_id INT NOT NULL,
    reported_by_id INT NOT NULL,
    description TEXT NOT NULL,
    report_date DATE NOT NULL,
    status ENUM('pending', 'in_progress', 'done') NOT NULL DEFAULT 'pending',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_maintenance_resource FOREIGN KEY (resource_id) REFERENCES resources(id) ON DELETE CASCADE,
    CONSTRAINT fk_maintenance_reporter FOREIGN KEY (reported_by_id) REFERENCES users(id),
    INDEX ix_maintenance_resource_status (resource_id, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS resource_allocations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    resource_id INT NOT NULL,
    user_id INT NOT NULL,
    booking_id INT NULL,
    allocated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expected_return_at DATETIME NOT NULL,
    returned_at DATETIME NULL,
    status ENUM('active', 'returned', 'overdue', 'lost', 'damaged') NOT NULL DEFAULT 'active',
    notes TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_allocations_resource FOREIGN KEY (resource_id) REFERENCES resources(id),
    CONSTRAINT fk_allocations_user FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT fk_allocations_booking FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE SET NULL,
    INDEX ix_allocations_resource_status (resource_id, status),
    INDEX ix_allocations_user_status (user_id, status),
    INDEX ix_allocations_return_status (expected_return_at, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    notification_type VARCHAR(50) NOT NULL,
    title VARCHAR(160) NOT NULL,
    message VARCHAR(500) NOT NULL,
    related_entity VARCHAR(50) NULL,
    related_id VARCHAR(50) NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notifications_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX ix_notifications_user_read (user_id, is_read),
    INDEX ix_notifications_created_at (created_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    actor_id INT NULL,
    action VARCHAR(50) NOT NULL,
    entity_type VARCHAR(50) NOT NULL,
    entity_id VARCHAR(50) NOT NULL,
    details JSON NULL,
    ip_address VARCHAR(45) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_logs_actor FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX ix_audit_logs_actor (actor_id),
    INDEX ix_audit_logs_action (action),
    INDEX ix_audit_logs_entity (entity_type, entity_id),
    INDEX ix_audit_logs_created_at (created_at)
) ENGINE=InnoDB;

-- IRMS locking pattern used in the Python service layer:
-- START TRANSACTION;
-- SELECT id FROM resources WHERE id = ? FOR UPDATE;
-- SELECT id FROM bookings WHERE resource_id = ? AND booking_date = ?
--   AND status = 'approved' AND start_time < ? AND end_time > ?;
-- INSERT INTO bookings (...); -- only if no overlap exists
-- COMMIT;

CREATE TABLE IF NOT EXISTS waitlist_entries (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    resource_id INT NOT NULL,
    booking_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    priority INT NOT NULL DEFAULT 3,
    status VARCHAR(20) NOT NULL DEFAULT 'waiting',
    booking_id INT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (resource_id) REFERENCES resources(id),
    FOREIGN KEY (booking_id) REFERENCES bookings(id),
    INDEX ix_waitlist_resource_status (resource_id, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS booking_bundles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bundle_items (
    bundle_id INT NOT NULL,
    booking_id INT NOT NULL UNIQUE,
    PRIMARY KEY (bundle_id, booking_id),
    FOREIGN KEY (bundle_id) REFERENCES booking_bundles(id) ON DELETE CASCADE,
    FOREIGN KEY (booking_id) REFERENCES bookings(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS timetable_plans (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    entries JSON NOT NULL,
    created_by INT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (created_by) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS campus_locations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    x DOUBLE NOT NULL,
    y DOUBLE NOT NULL
) ENGINE=InnoDB;
