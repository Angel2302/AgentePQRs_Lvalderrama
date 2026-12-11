# ---------- Build (Create React App) ----------
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG PUBLIC_URL
ARG REACT_APP_API_URL
ARG REACT_APP_EMBEBIDO=1
ENV PUBLIC_URL=$PUBLIC_URL \
    REACT_APP_API_URL=$REACT_APP_API_URL
RUN npm run build

# ---------- Servir estáticos ----------
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/build /usr/share/nginx/html
EXPOSE 80
