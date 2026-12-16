// TD TRADER - Responsive Layout & Overflow Regression Tests
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:td_trader/main.dart';
import 'package:td_trader/core/providers/app_state_providers.dart';
import 'package:td_trader/core/widgets/connect_account_dialog.dart';
import 'package:td_trader/features/exchanges/universal_exchange_hub_screen.dart';

void main() {
  testWidgets('TD TRADER renders cleanly without overflow on narrow mobile (360x780)',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(360, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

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
    expect(tester.takeException(), isNull);

    // Cycle through all 5 bottom navigation tabs on 360dp width
    for (final label in ['Terminal', 'TD Voice', 'Risk Guard', 'Strategy', 'Scanner']) {
      await tester.tap(find.text(label));
      await tester.pump();
      expect(tester.takeException(), isNull);
    }

    // Open Connect Account Dialog on 360dp width and confirm zero overflow
    final BuildContext ctx = tester.element(find.byType(Scaffold).first);
    showConnectMetaTraderDialog(ctx);
    await tester.pump();
    expect(tester.takeException(), isNull);
  });

  testWidgets('UniversalExchangeHubScreen renders cleanly on 360x780 mobile',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(360, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      const MaterialApp(
        home: UniversalExchangeHubScreen(),
      ),
    );
    await tester.pump();
    expect(find.text('UNIVERSAL MULTI-EXCHANGE HUB'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
