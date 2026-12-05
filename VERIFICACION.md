# Validación de la actualización

- 72 pruebas Python aprobadas: horarios y límite de inicio, limpieza mínima exacta antes y después de medianoche, precios, extras, pagos, nómina actual separada de próxima semana, cierre de semana, acomodo idempotente y atómico, bajas sin pérdida de historial, un único sobre en el casino del último turno, maestros de ceremonias, separación de pagos del cliente, tarifas futuras, contrato y PDF, respaldo, revisión e idempotencia de guardado.
- Incluyen arranque de Streamlit y aceptación/rechazo de cambios recibidos por Components v2.
- Recorrido de interfaz con servidor Python aprobado: alta → precio/extras → cobro → contrato → acomodo semanal → cambio de necesidades → pago al personal → listas desplegables por casino → edición y eliminación → baja con historial → rechazo de revisión antigua.
- La interfaz se prueba en DOM simulado con Shadow DOM; no sustituye probar el enlace desplegado en un teléfono real.
- Contrato de dos páginas y etiquetas carta 2 × 5 renderizados y revisados visualmente. Las fuentes se incorporan al PDF para impresión consistente. El contenido largo genera continuaciones.
- No se modificó el repositorio del propietario ni se desplegó a Streamlit. La base PostgreSQL del propietario no se probó con sus credenciales.

Se verifican preparación manual desde martes sin pagar turnos futuros del fin de semana, comparación con la siguiente semana, avisos manuales, preparación idempotente, rotación que ignora historia anterior a 14 días y rechazo atómico si falta personal.

Las fechas de los casos semanales se fijan en los tests. En la app se utiliza la fecha real de America/Mexico_City. La semana va de lunes a domingo y un turno se imputa a su fecha de inicio, aunque termine de madrugada.

En modo pruebas los datos viven en la sesión de Streamlit. En modo compartido se conserva el esquema PostgreSQL calderon_v2; la actualización no vacía la base. Se recomienda descargar el respaldo antes de reiniciar una sesión de pruebas.

Se verificó el arranque con un backend viejo ya presente en sys.modules y la carga de un backend actualizado dentro del mismo proceso Python, con reglas y almacenamiento de la misma versión.

Se verifican puestos obligatorios aunque se soliciten cantidades cero, meseros por invitados y mesas (incluidos 45, 55, 60 y 75 invitados), reparto con escasez hasta tres mesas por persona, mínimos para varios casinos simultáneos, uso de meseros sobrantes, preparación repetida sin duplicados, captura de invitados y conservación de la operación sin guardados parciales. La interfaz prueba el cálculo de 45 invitados y que el mínimo de Barra no pueda omitirse al preparar.

Se verifican las nueve tarifas por evento, Garrotero, importe y número de eventos ya trabajados del sobre, preservación de registros históricos y pantalla de Sobres con exactamente cuatro listas, sin controles de configuración o pagos.

Se prueba el ejemplo de dos eventos trabajados en la semana 1: $640 para un mesero, con dos turnos de Anakai en la semana 2 sólo como información. Al realizar esos turnos en la semana 2, el nuevo sobre suma $640 y queda sin próximos eventos. Los depósitos y liquidaciones del cliente no modifican ninguno de esos importes.

Se verifica el ejemplo aislado de 40 empleados y tres eventos: Esmeralda 5/12/2026 trabajado en simulación y Anakai 12/12 y 13/12 sin asignaciones iniciales. Preparar crea 30 asignaciones futuras, mantiene las 12 de la semana 1, genera 12 sobres por $4,060 y conserva exactamente el estado al repetir. AppTest comprueba activar la demostración, preparar y volver a la sesión original sin reemplazarla. Se comprueba que el reloj simulado no afecte la validación normal de eventos futuros. El segundo recorrido DOM/Python prueba las fechas, importes, avisos y ausencia de duplicados.
