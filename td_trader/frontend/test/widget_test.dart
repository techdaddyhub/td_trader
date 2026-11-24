// This is a basic Flutter widget test.
//
// To perform an interaction with a widget in your test, use the WidgetTester
// utility in the flutter_test package. For example, you can send tap and scroll
// gestures. You can also use WidgetTester to find child widgets in the widget
// tree, read text, and verify that the values of widget properties are correct.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:td_trader/main.dart';
import 'package:td_trader/core/providers/app_state_providers.dart';

void main() {
  testWidgets('TD TRADER app builds successfully', (WidgetTester tester) async {
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider(create: (_) => ScannerProvider()),
          ChangeNotifierProvider(create: (_) => VoiceProvider()),
          ChangeNotifierProvider(create: (_) => RiskProvider()),
          ChangeNotifierProvider(create: (_) => AccountProvider()),
        ],
        child: const TDTraderApp(),
      ),
    );

    await tester.pump();
    expect(find.byType(MaterialApp), findsOneWidget);
  });
}
