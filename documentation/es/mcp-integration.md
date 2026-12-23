# Guía de Integración MCP (Model Context Protocol)

Esta guía explica cómo conectar un cliente MCP con el Agentic Swarm Marketplace, descubrir herramientas, invocar SKUs de pago, y completar el flujo HTTP 402 con USDC en Base.

## 1. Conexión del Cliente MCP

Configure su cliente MCP para conectarse al servidor del marketplace utilizando el transporte estándar (STDIO o SSE):

```json
{
  "mcpServers": {
    "agentic-swarm": {
      "command": "node",
      "args": ["path/to/agentic-swarm-mcp-server.js"],
      "env": {
        "T54_SELLER_PUBLIC_BASE_URL": "https://api.agentic-swarm-marketplace.com/t54"
      }
    }
  }
}
```

## 2. Descubrimiento de Herramientas

Una vez conectado, el cliente puede solicitar las herramientas disponibles:

* `GET /health` - Liveness y comprobación de estado sin pago (no requiere 402).
* `GET /x402/v1/airdrop-intelligence` - Evaluación constitution-first de airdrop / incentivos (Requiere pago).
* `GET /x402/v1/preflight` - Verificación previa de contratos en Base y direcciones de pago.

## 3. Flujo HTTP 402 y x402 sobre Base USDC

Los SKUs de pago devuelven un código de estado **HTTP 402 Payment Required** si no se incluye un comprobante de pago válido.

1. **Solicitud inicial:** El cliente envía una petición GET o POST a la ruta de pago.
2. **Respuesta 402:** El servidor responde con las cabeceras x402 y un cuerpo JSON describiendo el activo requerido (`0x833589fcd6edb6e08f4c7c32d4f71b54bda02913` - USDC en Base), el monto y la dirección `payTo`.
3. **Pago en Base USDC:** El agente ejecuta la transacción de USDC en la red Base (Chain ID 8453) hacia la dirección de recepción proporcionada.
4. **Reintento con prueba:** El cliente reintenta la llamada incluyendo la firma o hash de pago en la cabecera correspondiente (`PAYMENT-SIGNATURE` o equivalente).

## 4. Ejemplo Práctico (OpenAPI)

### Ejemplo de respuesta 402:
```json
{
  "x402Version": 2,
  "accepts": [
    {
      "scheme": "exact",
      "network": "eip155:8453",
      "asset": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
      "payTo": "0x408f39B19266022FeC03076091e59D1f4f163658",
      "amount": "1000000"
    }
  ],
  "error": "Payment Required"
}
```

## 5. Manejo de Errores y Solución de Problemas

* **Error 402 sin cabeceras:** Verifique que el cliente esté interpretando correctamente el esquema x402.
* **Fallo de transacción en Base:** Asegúrese de tener suficiente saldo de gas ETH en Base para cubrir la transacción de USDC y que el monedero esté correctamente configurado en la red Base (Chain ID 8453).
* **Dirección de pago inválida:** Confirme las direcciones oficiales en `docs/identity/basescan-nametag.json`.
