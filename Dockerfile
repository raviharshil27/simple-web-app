FROM nginxinc/nginx-unprivileged:1.27-alpine

ENV PORT=8080
ENV NGINX_ENVSUBST_FILTER=^PORT$

COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY index.html style.css app.js /usr/share/nginx/html/

EXPOSE 8080
