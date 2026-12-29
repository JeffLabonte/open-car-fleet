#!/bin/sh
set -eu

case "${WEB_CUTOVER_MODE:-shadow}:${WEB_NGINX_CONFIG:-nginx.conf}" in
    shadow:nginx.conf|react:nginx.conf.react|django:nginx.conf.rollback)
        exec nginx -c "/etc/nginx/${WEB_NGINX_CONFIG:-nginx.conf}" -g 'daemon off;'
        ;;
    *)
        echo "WEB_CUTOVER_MODE and WEB_NGINX_CONFIG must select a matching checked-in route" >&2
        exit 64
        ;;
esac
