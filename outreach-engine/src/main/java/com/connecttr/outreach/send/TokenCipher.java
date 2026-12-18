package com.connecttr.outreach.send;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.Arrays;
import java.util.Base64;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * Decrypts refresh tokens the Python API stored (app/services/mailbox_crypto.py):
 * "v1." + base64url(12-byte nonce + AES-256-GCM ciphertext + 16-byte tag),
 * associated data "connecttr-mailbox".
 */
public final class TokenCipher {

    private static final byte[] AAD = "connecttr-mailbox".getBytes(StandardCharsets.UTF_8);
    private final SecretKeySpec key;

    public TokenCipher(String base64Key) {
        if (base64Key == null || base64Key.isBlank()) {
            throw new IllegalStateException("MAILBOX_TOKEN_KEY is not set; the engine can't read Gmail tokens");
        }
        String k = base64Key.trim().replace('-', '+').replace('_', '/');
        byte[] raw = Base64.getMimeDecoder().decode(k);
        if (raw.length != 32) {
            throw new IllegalStateException("MAILBOX_TOKEN_KEY must decode to 32 bytes");
        }
        this.key = new SecretKeySpec(raw, "AES");
    }

    public String decrypt(String token) {
        if (token == null || !token.startsWith("v1.")) {
            throw new IllegalArgumentException("unknown token format");
        }
        byte[] data = Base64.getUrlDecoder().decode(token.substring(3));
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, Arrays.copyOfRange(data, 0, 12)));
            c.updateAAD(AAD);
            return new String(c.doFinal(data, 12, data.length - 12), StandardCharsets.UTF_8);
        } catch (GeneralSecurityException e) {
            throw new IllegalArgumentException("token does not decrypt with this MAILBOX_TOKEN_KEY", e);
        }
    }
}
