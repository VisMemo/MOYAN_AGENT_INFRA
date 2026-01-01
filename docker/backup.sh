#!/bin/bash
# =============================================================================
# MOYAN Memory API - Backup Script
# =============================================================================
# Usage: ./docker/backup.sh [backup_dir]
#
# This script creates timestamped backups of:
#   - Qdrant vector database
#   - Neo4j graph database
#
# Add to crontab for automated backups:
#   0 3 * * * /path/to/project/docker/backup.sh >> /var/log/moyan-backup.log 2>&1
# =============================================================================

set -euo pipefail

# Configuration
BACKUP_BASE_DIR="${1:-./backups}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="${BACKUP_BASE_DIR}/${TIMESTAMP}"
RETENTION_DAYS=7

# Volume names (must match docker-compose.yml)
QDRANT_VOLUME="moyan_qdrant_data"
NEO4J_VOLUME="moyan_neo4j_data"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${GREEN}[INFO]${NC} $(date '+%Y-%m-%d %H:%M:%S') $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $(date '+%Y-%m-%d %H:%M:%S') $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $(date '+%Y-%m-%d %H:%M:%S') $1"
}

# Create backup directory
mkdir -p "${BACKUP_DIR}"
log_info "Starting backup to ${BACKUP_DIR}"

# Backup Qdrant
log_info "Backing up Qdrant data..."
if docker volume inspect "${QDRANT_VOLUME}" > /dev/null 2>&1; then
    docker run --rm \
        -v "${QDRANT_VOLUME}:/data:ro" \
        -v "$(pwd)/${BACKUP_DIR}:/backup" \
        alpine tar czf /backup/qdrant_backup.tar.gz -C /data .
    log_info "Qdrant backup completed: qdrant_backup.tar.gz"
else
    log_warn "Qdrant volume not found, skipping..."
fi

# Backup Neo4j
log_info "Backing up Neo4j data..."
if docker volume inspect "${NEO4J_VOLUME}" > /dev/null 2>&1; then
    docker run --rm \
        -v "${NEO4J_VOLUME}:/data:ro" \
        -v "$(pwd)/${BACKUP_DIR}:/backup" \
        alpine tar czf /backup/neo4j_backup.tar.gz -C /data .
    log_info "Neo4j backup completed: neo4j_backup.tar.gz"
else
    log_warn "Neo4j volume not found, skipping..."
fi

# Calculate backup size
BACKUP_SIZE=$(du -sh "${BACKUP_DIR}" | cut -f1)
log_info "Total backup size: ${BACKUP_SIZE}"

# Clean up old backups
log_info "Cleaning up backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_BASE_DIR}" -maxdepth 1 -type d -mtime +${RETENTION_DAYS} -exec rm -rf {} \; 2>/dev/null || true

# List remaining backups
BACKUP_COUNT=$(find "${BACKUP_BASE_DIR}" -maxdepth 1 -type d | wc -l)
log_info "Backup completed. Total backups: $((BACKUP_COUNT - 1))"

# Verify backup integrity
log_info "Verifying backup integrity..."
for file in "${BACKUP_DIR}"/*.tar.gz; do
    if [ -f "$file" ]; then
        if gzip -t "$file" 2>/dev/null; then
            log_info "  ✓ $(basename "$file") is valid"
        else
            log_error "  ✗ $(basename "$file") is corrupted!"
            exit 1
        fi
    fi
done

log_info "All backups verified successfully!"
echo ""
echo "Backup location: ${BACKUP_DIR}"
echo "Files:"
ls -lh "${BACKUP_DIR}"

