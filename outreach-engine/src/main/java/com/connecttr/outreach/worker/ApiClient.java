package com.connecttr.outreach.worker;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Map;

import com.connecttr.outreach.config.OutreachProperties;

import tools.jackson.databind.ObjectMapper;

/** Hands replies to the Python API, which classifies them and drafts the answer. */
public class ApiClient {

    private final OutreachProperties.Api config;
    private final HttpClient http;
    private final ObjectMapper json;

    public ApiClient(OutreachProperties.Api config, HttpClient http, ObjectMapper json) {
        this.config = config;
        this.http = http;
        this.json = json;
    }

    public boolean configured() {
        return config.secret() != null && !config.secret().isBlank();
    }

    /** POST /emailhub/webhooks/gmail/inbound. Returns the API's "status" (stored, duplicate, bounce, orphaned). */
    public String postInbound(Map<String, Object> body) throws IOException, InterruptedException {
        HttpRequest req = HttpRequest.newBuilder(URI.create(config.url().replaceAll("/+$", "")
                        + "/emailhub/webhooks/gmail/inbound"))
                .timeout(Duration.ofSeconds(60))
                .header("Content-Type", "application/json")
                .header("X-API-KEY", config.secret())
                .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body)))
                .build();
        HttpResponse<String> r = http.send(req, HttpResponse.BodyHandlers.ofString());
        if (r.statusCode() != 200) {
            throw new IOException("API HTTP " + r.statusCode() + ": " + r.body());
        }
        return json.readTree(r.body()).path("status").asString("");
    }
}
