// TD TRADER - IO (Android / iOS / Desktop) Direct Deriv Token Verification (v1 REST + Legacy v3 Fallback)
// Copyright (c) 2026 TechDaddy. All rights reserved.

import 'dart:async';
import 'dart:convert';
import 'dart:io';

Future<Map<String, dynamic>> directVerifyDerivToken(
  String apiToken, {
  String appId = '1089',
}) async {
  final token = apiToken.trim();
  final cleanAppId = appId.replaceAll(RegExp(r'[^0-9]'), '').isEmpty
      ? '1089'
      : appId.replaceAll(RegExp(r'[^0-9]'), '');

  // 1. Try Deriv 2026 Production REST API v1 first (api.derivws.com)
  String v1Error = '';
  HttpClient? client;
  try {
    client = HttpClient()..connectionTimeout = const Duration(seconds: 6);
    final uri = Uri.parse('https://api.derivws.com/trading/v1/options/accounts');
    final request = await client.getUrl(uri).timeout(const Duration(seconds: 6));
    request.headers.set('Authorization', 'Bearer $token');
    request.headers.set('Deriv-App-ID', cleanAppId);
    request.headers.set('Accept', 'application/json');
    request.headers.set(
      'User-Agent',
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    );

    final response = await request.close().timeout(const Duration(seconds: 6));
    final body = await response.transform(utf8.decoder).join();

    if (response.statusCode == 200) {
      final decoded = jsonDecode(body);
      final rawData = (decoded is Map<String, dynamic>)
          ? (decoded['data'] ?? decoded)
          : decoded;
      final List<dynamic> accounts = rawData is List
          ? rawData
          : (rawData is Map ? [rawData] : <dynamic>[]);

      if (accounts.isNotEmpty) {
        final primary = accounts.firstWhere(
          (a) =>
              a is Map &&
              (a['status']?.toString().toLowerCase() ?? 'active') == 'active',
          orElse: () => accounts.first,
        ) as Map;

        final loginid =
            (primary['account_id'] ?? primary['loginid'] ?? '').toString();
        final acctType =
            (primary['account_type'] ?? '').toString().toLowerCase();
        final isVirtual = acctType == 'demo' ||
            primary['is_virtual'] == 1 ||
            primary['is_virtual'] == true ||
            loginid.toUpperCase().startsWith('VRTC') ||
            loginid.toUpperCase().startsWith('DOT');
        final balance = (primary['balance'] is num)
            ? (primary['balance'] as num).toDouble()
            : double.tryParse(primary['balance']?.toString() ?? '0') ?? 0.0;
        final currency = (primary['currency'] ?? 'USD').toString().toUpperCase();

        return {
          'verified': true,
          'api_version': 'v1',
          'loginid': loginid,
          'is_virtual': isVirtual,
          'recommended_platform':
              isVirtual ? 'DERIV_API_DEMO' : 'DERIV_API_LIVE',
          'balance': balance,
          'currency': currency,
          'email': (primary['email'] ?? '').toString(),
          'fullname': (primary['fullname'] ?? '').toString(),
          'app_id': cleanAppId,
          'server': 'api.derivws.com (AppID: $cleanAppId)',
        };
      }
      v1Error = 'No Deriv options accounts found for this token.';
    } else {
      v1Error = 'HTTP ${response.statusCode}: ${body.trim()}';
    }
  } catch (e) {
    v1Error = e.toString();
  } finally {
    client?.close(force: true);
  }

  // 2. Fallback to Legacy Deriv v3 WebSocket (fast 5s timeout)
  WebSocket? ws;
  try {
    final url =
        'wss://ws.derivws.com/websockets/v3?app_id=$cleanAppId&l=EN&brand=deriv';
    ws = await WebSocket.connect(
      url,
      headers: {
        'Origin': 'https://app.deriv.com',
        'User-Agent':
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
      },
    ).timeout(const Duration(seconds: 5));

    ws.add(jsonEncode({'authorize': token}));
    final raw = await ws.first.timeout(const Duration(seconds: 5));
    await ws.close();

    final decoded = jsonDecode(raw.toString());
    if (decoded is Map<String, dynamic>) {
      if (decoded.containsKey('error')) {
        final err = decoded['error'] as Map<String, dynamic>? ?? {};
        final code = err['code']?.toString() ?? 'AUTH';
        final message = err['message']?.toString() ?? 'Invalid Deriv token';
        throw Exception('$code: $message');
      }

      final auth = decoded['authorize'] as Map<String, dynamic>? ?? {};
      final isVirtual =
          (auth['is_virtual'] == 1 || auth['is_virtual'] == true);
      final loginid = auth['loginid']?.toString() ?? '';
      final balance = (auth['balance'] is num)
          ? (auth['balance'] as num).toDouble()
          : 0.0;
      final currency = auth['currency']?.toString() ?? 'USD';

      return {
        'verified': true,
        'api_version': 'v3',
        'loginid': loginid,
        'is_virtual': isVirtual,
        'recommended_platform':
            isVirtual ? 'DERIV_API_DEMO' : 'DERIV_API_LIVE',
        'balance': balance,
        'currency': currency,
        'email': auth['email']?.toString() ?? '',
        'fullname': auth['fullname']?.toString() ?? '',
        'app_id': cleanAppId,
        'server': 'ws.derivws.com (AppID: $cleanAppId)',
      };
    }
  } catch (e) {
    final errStr = e.toString();
    if (errStr.contains('InvalidToken') ||
        errStr.contains('InputValidationFailed') ||
        errStr.contains('AuthorizationRequired')) {
      rethrow;
    }
    final effectiveErr = v1Error.isNotEmpty ? v1Error : e.toString();
    if (effectiveErr.contains('Invalid token format')) {
      throw Exception(
        'Deriv legacy v3 gateway rejected connection. Please generate a Personal Access Token (PAT) + App ID at developers.deriv.com with trade scope.',
      );
    }
    throw Exception(
      'Deriv verification failed ($effectiveErr). Check your Deriv API Token and App ID.',
    );
  } finally {
    try {
      await ws?.close();
    } catch (_) {}
  }

  throw Exception(
      'Deriv verification failed. Please check your Deriv API Token and App ID.');
}
