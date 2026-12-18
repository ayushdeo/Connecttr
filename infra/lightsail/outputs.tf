output "static_ip" {
  description = "Point your domain's A record here, and set it as the LIGHTSAIL_HOST repository variable"
  value       = aws_lightsail_static_ip.app.ip_address
}

output "ssh" {
  value = "ssh ubuntu@${aws_lightsail_static_ip.app.ip_address}"
}
