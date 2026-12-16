// Copyright (c) 2026 TechDaddy. All rights reserved.
// TD TRADER v3.0.0 — Universal Multi-Exchange Hybrid AI Hub (Responsive & Overflow-Proof)

import 'package:flutter/material.dart';
import '../../core/theme/app_theme.dart';
import '../../core/services/api_service.dart';

class UniversalExchangeHubScreen extends StatefulWidget {
  const UniversalExchangeHubScreen({super.key});

  @override
  State<UniversalExchangeHubScreen> createState() =>
      _UniversalExchangeHubScreenState();
}

class _UniversalExchangeHubScreenState
    extends State<UniversalExchangeHubScreen> {
  String _selectedAssetClass = 'ALL';
  String _reportingCurrency = 'USD';
  bool _isLoading = true;
  bool _isCertifying = false;
  String? _error;
  Map<String, dynamic>? _dashboard;
  List<dynamic> _connectors = [];

  final List<String> _assetFilters = const [
    'ALL',
    'CRYPTO',
    'FOREX',
    'STOCKS',
    'ETF',
    'FUTURES',
    'COMMODITIES',
    'BONDS',
    'SYNTHETICS',
  ];

  final List<String> _currencies = const ['USD', 'EUR', 'GBP', 'AUD', 'CAD'];

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    setState(() {
      _isLoading = true;
      _error = null;
    });
    try {
      final results = await Future.wait([
        apiService.getUniversalDashboard(
          reportingCurrency: _reportingCurrency,
          assetClass: _selectedAssetClass,
        ),
        apiService.getUniversalConnectors(assetClass: _selectedAssetClass),
      ]);
      if (!mounted) return;
      setState(() {
        _dashboard = results[0];
        _connectors = (results[1]['connectors'] as List?) ?? [];
        _isLoading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = ApiService.formatUserFriendlyError(e);
        _isLoading = false;
      });
    }
  }

  Future<void> _runCertification() async {
    setState(() => _isCertifying = true);
    try {
      final res = await apiService.certifyAllConnectors();
      if (!mounted) return;
      await _loadData();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
              'Connector Certification: ${res['certified_count']}/${res['total_connectors']} adapters passed!'),
          backgroundColor: AppColors.bullishGreen,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Certification failed: $e'),
          backgroundColor: AppColors.bearishRed,
        ),
      );
    } finally {
      if (mounted) setState(() => _isCertifying = false);
    }
  }

  Future<void> _toggleGlobalShutdown(bool enable) async {
    try {
      await apiService.toggleGlobalEmergencyShutdown(
        enable,
        enable
            ? 'Global emergency kill switch activated from mobile app'
            : 'Global trading resumed by user',
      );
      if (!mounted) return;
      await _loadData();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(enable
              ? 'GLOBAL EMERGENCY SHUTDOWN ACTIVE — All automated trading halted.'
              : 'Global Shutdown lifted — Automated execution permitted.'),
          backgroundColor:
              enable ? AppColors.bearishRed : AppColors.bullishGreen,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
            content: Text('Shutdown toggle error: $e'),
            backgroundColor: AppColors.bearishRed),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final portfolio =
        (_dashboard?['portfolio'] as Map<String, dynamic>?) ?? const {};
    final risk =
        (_dashboard?['risk_guardian'] as Map<String, dynamic>?) ?? const {};
    final hybridAi =
        (_dashboard?['hybrid_ai'] as Map<String, dynamic>?) ?? const {};
    final isHalted = risk['global_emergency_shutdown'] == true;
    final breakdown = (portfolio['currency_breakdown'] as List?) ?? const [];

    return Scaffold(
      appBar: AppBar(
        title: const FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Text('UNIVERSAL MULTI-EXCHANGE HUB'),
        ),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh, color: AppColors.binanceGold),
            onPressed: _isLoading ? null : _loadData,
          ),
        ],
      ),
      body: Column(
        children: [
          // Asset Class Filter Chips
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            child: Row(
              children: _assetFilters.map((ac) {
                final selected = _selectedAssetClass == ac;
                return Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: FilterChip(
                    label: Text(ac, style: const TextStyle(fontSize: 11)),
                    selected: selected,
                    selectedColor: AppColors.binanceGold.withValues(alpha: 0.2),
                    checkmarkColor: AppColors.binanceGold,
                    backgroundColor: AppColors.surface,
                    onSelected: (_) {
                      setState(() => _selectedAssetClass = ac);
                      _loadData();
                    },
                  ),
                );
              }).toList(),
            ),
          ),

          Expanded(
            child: _isLoading
                ? const Center(
                    child: CircularProgressIndicator(
                        color: AppColors.binanceGold))
                : _error != null
                    ? Center(
                        child: Padding(
                          padding: const EdgeInsets.all(20),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              const Icon(Icons.cloud_off,
                                  color: AppColors.bearishRed, size: 36),
                              const SizedBox(height: 10),
                              Text(_error!,
                                  textAlign: TextAlign.center,
                                  style: const TextStyle(fontSize: 12.5)),
                              const SizedBox(height: 12),
                              ElevatedButton(
                                onPressed: _loadData,
                                child: const Text('RETRY'),
                              ),
                            ],
                          ),
                        ),
                      )
                    : ListView(
                        padding: const EdgeInsets.all(14),
                        children: [
                          // 1. Multi-Currency Portfolio Overview (Explicit FX Conversion)
                          Card(
                            color: AppColors.surface,
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(12),
                              side: const BorderSide(
                                  color: AppColors.binanceGold, width: 1.2),
                            ),
                            child: Padding(
                              padding: const EdgeInsets.all(14),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Row(
                                    children: [
                                      const Expanded(
                                        child: Text(
                                          'UNIFIED MULTI-CURRENCY PORTFOLIO',
                                          maxLines: 1,
                                          overflow: TextOverflow.ellipsis,
                                          style: TextStyle(
                                              color: AppColors.binanceGold,
                                              fontWeight: FontWeight.bold,
                                              fontSize: 12),
                                        ),
                                      ),
                                      const SizedBox(width: 8),
                                      DropdownButton<String>(
                                        value: _reportingCurrency,
                                        dropdownColor: AppColors.surface,
                                        underline: const SizedBox(),
                                        isDense: true,
                                        style: const TextStyle(
                                            color: AppColors.binanceGold,
                                            fontWeight: FontWeight.bold,
                                            fontSize: 12),
                                        items: _currencies
                                            .map((c) => DropdownMenuItem(
                                                value: c, child: Text(c)))
                                            .toList(),
                                        onChanged: (val) {
                                          if (val != null) {
                                            setState(() =>
                                                _reportingCurrency = val);
                                            _loadData();
                                          }
                                        },
                                      ),
                                    ],
                                  ),
                                  const SizedBox(height: 6),
                                  FittedBox(
                                    fit: BoxFit.scaleDown,
                                    alignment: Alignment.centerLeft,
                                    child: Text(
                                      '${portfolio['reporting_currency'] ?? _reportingCurrency} ${(portfolio['total_in_reporting_currency'] ?? 0).toString()}',
                                      style: const TextStyle(
                                          fontSize: 22,
                                          fontWeight: FontWeight.w900,
                                          color: Colors.white),
                                    ),
                                  ),
                                  const SizedBox(height: 4),
                                  Text(
                                    (portfolio['fx_disclaimer'] ??
                                            'Explicit FX conversion applied per currency.')
                                        .toString(),
                                    style: const TextStyle(
                                        color: AppColors.textSecondary,
                                        fontSize: 10.5),
                                  ),
                                  if (breakdown.isNotEmpty) ...[
                                    const Divider(
                                        color: AppColors.border, height: 16),
                                    Wrap(
                                      spacing: 8,
                                      runSpacing: 6,
                                      children: breakdown.map((b) {
                                        final item =
                                            b as Map<String, dynamic>;
                                        return Container(
                                          padding: const EdgeInsets.symmetric(
                                              horizontal: 8, vertical: 4),
                                          decoration: BoxDecoration(
                                            color: AppColors.surfaceLight,
                                            borderRadius:
                                                BorderRadius.circular(6),
                                          ),
                                          child: Text(
                                            '${item['currency']}: ${item['native_amount']} (FX ${item['fx_rate']})',
                                            style: const TextStyle(
                                                fontSize: 10.5,
                                                color: Colors.white),
                                          ),
                                        );
                                      }).toList(),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                          const SizedBox(height: 12),

                          // 2. Hybrid AI & Global Emergency Shutdown Strip
                          Card(
                            color: AppColors.surface,
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(12),
                              side: BorderSide(
                                color: isHalted
                                    ? AppColors.bearishRed
                                    : AppColors.border,
                              ),
                            ),
                            child: Padding(
                              padding: const EdgeInsets.all(14),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Row(
                                    children: [
                                      const Icon(Icons.memory,
                                          color: AppColors.binanceGold,
                                          size: 18),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: Text(
                                          'Hybrid AI: Local VPS (${hybridAi['local_vps_ai_operational'] == true ? "ONLINE" : "OFF"}) • External (${hybridAi['external_ai_provider'] ?? "fallback"})',
                                          maxLines: 2,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(
                                              fontSize: 12,
                                              fontWeight: FontWeight.bold),
                                        ),
                                      ),
                                    ],
                                  ),
                                  const SizedBox(height: 10),
                                  Row(
                                    children: [
                                      Expanded(
                                        child: ElevatedButton.icon(
                                          style: ElevatedButton.styleFrom(
                                            backgroundColor: isHalted
                                                ? AppColors.bullishGreen
                                                : AppColors.bearishRed,
                                            foregroundColor: isHalted
                                                ? Colors.black
                                                : Colors.white,
                                          ),
                                          icon: Icon(
                                              isHalted
                                                  ? Icons.play_arrow
                                                  : Icons.power_settings_new,
                                              size: 16),
                                          label: FittedBox(
                                            fit: BoxFit.scaleDown,
                                            child: Text(isHalted
                                                ? 'RESUME GLOBAL TRADING'
                                                : 'EMERGENCY SHUTDOWN'),
                                          ),
                                          onPressed: () =>
                                              _toggleGlobalShutdown(!isHalted),
                                        ),
                                      ),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: OutlinedButton.icon(
                                          style: OutlinedButton.styleFrom(
                                            foregroundColor:
                                                AppColors.binanceGold,
                                            side: const BorderSide(
                                                color: AppColors.binanceGold),
                                            padding: const EdgeInsets.symmetric(
                                                vertical: 11),
                                          ),
                                          icon: _isCertifying
                                              ? const SizedBox(
                                                  width: 14,
                                                  height: 14,
                                                  child:
                                                      CircularProgressIndicator(
                                                          strokeWidth: 2,
                                                          color: AppColors
                                                              .binanceGold))
                                              : const Icon(Icons.verified,
                                                  size: 16),
                                          label: const FittedBox(
                                            fit: BoxFit.scaleDown,
                                            child: Text('CERTIFY ADAPTERS'),
                                          ),
                                          onPressed: _isCertifying
                                              ? null
                                              : _runCertification,
                                        ),
                                      ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ),
                          const SizedBox(height: 14),

                          // 3. Extensible Connector Capability Registry
                          Text(
                            'REGISTERED VENUE CONNECTORS (${_connectors.length})',
                            style: const TextStyle(
                                color: AppColors.binanceGold,
                                fontWeight: FontWeight.bold,
                                fontSize: 12),
                          ),
                          const SizedBox(height: 8),
                          ..._connectors.map((raw) {
                            final c = raw as Map<String, dynamic>;
                            final certified = c['certified'] == true;
                            final classes =
                                (c['supported_asset_classes'] as List?)
                                        ?.join(', ') ??
                                    '';
                            final features = <String>[
                              if (c['spot'] == true) 'SPOT',
                              if (c['margin'] == true) 'MARGIN',
                              if (c['futures'] == true) 'FUTURES',
                              if (c['perpetuals'] == true) 'PERP',
                              if (c['options'] == true) 'OPTIONS',
                              if (c['trailing_stops'] == true) 'TRAILING',
                              if (c['transaction_simulation'] == true)
                                'TX SIM',
                            ];

                            return Card(
                              color: AppColors.surface,
                              margin: const EdgeInsets.only(bottom: 10),
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(10),
                                side: BorderSide(
                                  color: certified
                                      ? AppColors.bullishGreen
                                          .withValues(alpha: 0.5)
                                      : AppColors.border,
                                ),
                              ),
                              child: Padding(
                                padding: const EdgeInsets.all(12),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Expanded(
                                          child: Text(
                                            (c['display_name'] ??
                                                    c['venue_id'] ??
                                                    '')
                                                .toString(),
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                            style: const TextStyle(
                                                fontWeight: FontWeight.bold,
                                                fontSize: 13),
                                          ),
                                        ),
                                        const SizedBox(width: 8),
                                        Container(
                                          padding: const EdgeInsets.symmetric(
                                              horizontal: 6, vertical: 2),
                                          decoration: BoxDecoration(
                                            color: (certified
                                                    ? AppColors.bullishGreen
                                                    : AppColors.binanceGold)
                                                .withValues(alpha: 0.18),
                                            borderRadius:
                                                BorderRadius.circular(4),
                                          ),
                                          child: Text(
                                            certified ? 'CERTIFIED' : 'READY',
                                            style: TextStyle(
                                              color: certified
                                                  ? AppColors.bullishGreen
                                                  : AppColors.binanceGold,
                                              fontSize: 10,
                                              fontWeight: FontWeight.bold,
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 4),
                                    Text(
                                      '${c['venue_type']} • ${c['technology']} • $classes',
                                      maxLines: 2,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(
                                          color: AppColors.textSecondary,
                                          fontSize: 11),
                                    ),
                                    if (features.isNotEmpty) ...[
                                      const SizedBox(height: 8),
                                      Wrap(
                                        spacing: 6,
                                        runSpacing: 4,
                                        children: features
                                            .map((f) => Container(
                                                  padding: const EdgeInsets
                                                      .symmetric(
                                                      horizontal: 6,
                                                      vertical: 2),
                                                  decoration: BoxDecoration(
                                                    color:
                                                        AppColors.surfaceLight,
                                                    borderRadius:
                                                        BorderRadius.circular(
                                                            4),
                                                  ),
                                                  child: Text(f,
                                                      style: const TextStyle(
                                                          fontSize: 9.5,
                                                          fontWeight:
                                                              FontWeight.bold,
                                                          color: Colors.white)),
                                                ))
                                            .toList(),
                                      ),
                                    ],
                                  ],
                                ),
                              ),
                            );
                          }),
                        ],
                      ),
          ),
        ],
      ),
    );
  }
}
