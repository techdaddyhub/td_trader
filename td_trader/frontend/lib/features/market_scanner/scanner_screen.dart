// MODULE 1: AI MULTI-MARKET SCANNER SCREEN
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../core/config/app_config.dart';
import '../../core/models/models.dart';
import '../../core/providers/app_state_providers.dart';
import '../../core/services/api_service.dart';
import '../../core/widgets/common_widgets.dart';
import '../../core/widgets/connect_account_dialog.dart';
import '../settings/settings_screen.dart';

class MarketScannerScreen extends StatefulWidget {
  const MarketScannerScreen({super.key});

  @override
  State<MarketScannerScreen> createState() => _MarketScannerScreenState();
}

class _MarketScannerScreenState extends State<MarketScannerScreen> {
  bool _isSyncing = false;
  bool _isAutopilotBusy = false;
  bool _autopilotEnabled = true;
  String _autopilotProfile = 'BALANCED';
  int _autoOpenedCount = 0;
  Timer? _liveRefreshTimer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        Provider.of<ScannerProvider>(context, listen: false)
            .fetchOpportunities();
        _loadAutopilotStatus();
      }
    });
    _liveRefreshTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!mounted) return;
      Provider.of<ScannerProvider>(context, listen: false)
          .fetchOpportunities(silent: true);
      Provider.of<AccountProvider>(context, listen: false)
          .loadAccounts(silent: true);
      _loadAutopilotStatus();
    });
  }

  @override
  void dispose() {
    _liveRefreshTimer?.cancel();
    super.dispose();
  }

  Future<void> _loadAutopilotStatus() async {
    try {
      final status = await apiService.getAutopilotStatus();
      if (!mounted) return;
      final stats = (status['stats'] as Map<String, dynamic>?) ?? const {};
      setState(() {
        _autopilotEnabled = status['enabled'] == true;
        _autopilotProfile = (status['profile'] ?? 'BALANCED').toString();
        _autoOpenedCount =
            (stats['total_auto_trades_opened'] as num?)?.toInt() ?? 0;
      });
    } catch (_) {}
  }

  Future<void> _toggleAutopilot(bool enabled) async {
    setState(() => _isAutopilotBusy = true);
    try {
      await apiService.updateAutopilotConfig({'enabled': enabled});
      if (!mounted) return;
      setState(() => _autopilotEnabled = enabled);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(enabled
              ? 'Smart Auto-Pilot ACTIVE — Breakeven & Trailing Shield engaged.'
              : 'Smart Auto-Pilot PAUSED — Existing open trades remain protected.'),
          backgroundColor:
              enabled ? AppColors.bullishGreen : AppColors.warningAmber,
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text('Auto-Pilot error: $e'),
              backgroundColor: AppColors.bearishRed),
        );
      }
    } finally {
      if (mounted) setState(() => _isAutopilotBusy = false);
    }
  }

  Future<void> _setAutopilotProfile(String profile) async {
    setState(() => _isAutopilotBusy = true);
    try {
      await apiService.updateAutopilotConfig({'profile': profile});
      if (!mounted) return;
      setState(() => _autopilotProfile = profile);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Auto-Pilot protection preset set to $profile.'),
          backgroundColor: AppColors.primaryCyan,
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text('Profile error: $e'),
              backgroundColor: AppColors.bearishRed),
        );
      }
    } finally {
      if (mounted) setState(() => _isAutopilotBusy = false);
    }
  }

  Future<void> _runAutopilotNow() async {
    if (_isAutopilotBusy) return;
    setState(() => _isAutopilotBusy = true);
    final scanner = Provider.of<ScannerProvider>(context, listen: false);
    final accounts = Provider.of<AccountProvider>(context, listen: false);
    try {
      final res = await apiService.runAutopilotCycle();
      await scanner.fetchOpportunities(silent: true);
      await accounts.loadAccounts(silent: true);
      await _loadAutopilotStatus();
      final opened = (res['opened_trades'] as List?) ?? const [];
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(opened.isNotEmpty
                ? 'Auto-Pilot opened ${opened.length} protected trade(s)! Check Terminal.'
                : 'Live cycle complete (${res['opportunities_found']} fresh setups; strict Risk Shield active).'),
            backgroundColor: opened.isNotEmpty
                ? AppColors.bullishGreen
                : AppColors.primaryCyan,
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text('Cycle error: ${ApiService.formatUserFriendlyError(e)}'),
              backgroundColor: AppColors.bearishRed),
        );
      }
    } finally {
      if (mounted) setState(() => _isAutopilotBusy = false);
    }
  }

  Future<void> _syncAndRescan() async {
    if (_isSyncing) return;
    setState(() => _isSyncing = true);
    final scanner = Provider.of<ScannerProvider>(context, listen: false);
    try {
      try {
        await apiService.syncDerivTicks();
      } catch (_) {}
      await apiService.triggerScanNow();
      await scanner.fetchOpportunities();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
                'Live market sync complete (${scanner.opportunities.length} setups loaded).'),
            backgroundColor: AppColors.bullishGreen,
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
                'Sync error: ${e.toString().replaceAll("Exception: ", "")}'),
            backgroundColor: AppColors.bearishRed,
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _isSyncing = false);
    }
  }

  Future<void> _confirmAndTradeSetup(SignalModel opp) async {
    final accountProvider =
        Provider.of<AccountProvider>(context, listen: false);
    final account = accountProvider.activeAccount;
    if (account == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
              'No active account selected. Go to Trading or Account Manager to connect an account first.'),
          backgroundColor: AppColors.warningAmber,
        ),
      );
      return;
    }

    final lotsController = TextEditingController(text: '0.10');
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: Row(
          children: [
            Icon(
              opp.direction == 'BUY' ? Icons.trending_up : Icons.trending_down,
              color: opp.direction == 'BUY'
                  ? AppColors.bullishGreen
                  : AppColors.bearishRed,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                'Execute ${opp.direction} ${opp.instrument}',
                style: const TextStyle(fontSize: 16),
              ),
            ),
          ],
        ),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Account: ${account.brokerName} (${account.accountNumber}) [${account.platform}]',
              style: const TextStyle(
                  color: AppColors.binanceGold,
                  fontSize: 12,
                  fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 10),
            _buildMetricRow('Entry Price', opp.entryPrice.toString()),
            _buildMetricRow('Stop Loss', opp.stopLoss.toString()),
            _buildMetricRow('Take Profit', opp.takeProfit1.toString()),
            _buildMetricRow('AI Score', '${opp.score.toInt()}/100'),
            const SizedBox(height: 12),
            TextField(
              controller: lotsController,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(
                labelText: 'Lot Size / Volume',
                isDense: true,
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('CANCEL'),
          ),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: opp.direction == 'BUY'
                  ? AppColors.bullishGreen
                  : AppColors.bearishRed,
              foregroundColor: Colors.black,
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text('CONFIRM ${opp.direction}'),
          ),
        ],
      ),
    );

    final parsedLots = double.tryParse(lotsController.text.trim()) ?? 0.10;
    lotsController.dispose();
    if (confirmed != true || !mounted) return;

    try {
      await apiService.executeTrade({
        'account_id': account.id,
        'instrument': opp.instrument,
        'direction': opp.direction,
        'lots': parsedLots > 0 ? parsedLots : 0.10,
        'stop_loss': opp.stopLoss,
        'take_profit': opp.takeProfit1,
        'order_type': opp.direction,
      });
      await accountProvider.loadAccounts();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
                '${opp.direction} ${opp.instrument} sent to ${account.platform} (${account.accountNumber})!'),
            backgroundColor: AppColors.bullishGreen,
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        final cleanMsg = e
            .toString()
            .replaceAll('Exception: ', '')
            .replaceAll('RuntimeError: ', '')
            .trim();
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Execution blocked: $cleanMsg'),
            backgroundColor: AppColors.bearishRed,
            duration: const Duration(seconds: 6),
            action: cleanMsg.contains('MetaTrader EA bridge is offline')
                ? SnackBarAction(
                    label: 'PC-FREE DERIV',
                    textColor: AppColors.binanceGold,
                    onPressed: () => showConnectMetaTraderDialog(context),
                  )
                : null,
          ),
        );
      }
    }
  }

  void _showScoreBreakdownDialog(BuildContext context, SignalModel signal) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: Row(
          children: [
            ScoreBadge(score: signal.score, size: 36),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                '${signal.instrument} Score Breakdown',
                style:
                    const TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _buildMetricRow('Trend Alignment',
                '${signal.scoreBreakdown.trendAlignment} / 20.0'),
            _buildMetricRow('Technical Confirmation',
                '${signal.scoreBreakdown.technicalConfirmation} / 20.0'),
            _buildMetricRow(
                'Momentum', '${signal.scoreBreakdown.momentum} / 15.0'),
            _buildMetricRow('Market Structure',
                '${signal.scoreBreakdown.marketStructure} / 15.0'),
            _buildMetricRow(
                'Volatility', '${signal.scoreBreakdown.volatility} / 10.0'),
            _buildMetricRow(
                'Risk / Reward', '${signal.scoreBreakdown.riskReward} / 10.0'),
            _buildMetricRow('Strategy Validation',
                '${signal.scoreBreakdown.strategyValidation} / 10.0'),
            const Divider(color: AppColors.border),
            _buildMetricRow('Total Confluence Score',
                '${signal.scoreBreakdown.totalScore} / 100.0',
                isBold: true),
            const SizedBox(height: 8),
            Text('AI Rationale: ${signal.aiRationale}',
                style: const TextStyle(
                    color: AppColors.textSecondary, fontSize: 12)),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('CLOSE',
                style: TextStyle(color: AppColors.primaryCyan)),
          ),
        ],
      ),
    );
  }

  Widget _buildMetricRow(String label, String value, {bool isBold = false}) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Expanded(
            child: Text(
              label,
              overflow: TextOverflow.ellipsis,
              maxLines: 1,
              style: TextStyle(
                  fontSize: 12.5,
                  color: isBold ? Colors.white : AppColors.textSecondary,
                  fontWeight: isBold ? FontWeight.bold : FontWeight.normal),
            ),
          ),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              value,
              textAlign: TextAlign.end,
              overflow: TextOverflow.ellipsis,
              maxLines: 1,
              style: TextStyle(
                  fontSize: 12.5,
                  color: isBold ? AppColors.primaryCyan : Colors.white,
                  fontWeight: isBold ? FontWeight.bold : FontWeight.normal),
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scanner = Provider.of<ScannerProvider>(context);

    return Scaffold(
      appBar: AppBar(
        title: const FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Text('AI MULTI-MARKET SCANNER'),
        ),
        actions: [
          TextButton.icon(
            onPressed: _isSyncing ? null : _syncAndRescan,
            icon: _isSyncing
                ? const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(
                        strokeWidth: 2, color: AppColors.binanceGold),
                  )
                : const Icon(Icons.sync,
                    size: 16, color: AppColors.binanceGold),
            label: Text(
              _isSyncing ? 'SYNCING' : 'LIVE SYNC',
              style: const TextStyle(
                  color: AppColors.binanceGold,
                  fontWeight: FontWeight.bold,
                  fontSize: 11),
            ),
          ),
          IconButton(
            icon: const Icon(Icons.refresh, color: AppColors.primaryCyan),
            onPressed: () => scanner.fetchOpportunities(),
            tooltip: 'Rescan Markets',
          ),
        ],
      ),
      body: Column(
        children: [
          // Filter Chips by Market Category
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              children: AppConfig.marketCategories.map((cat) {
                final isSelected = scanner.selectedCategory == cat;
                return Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: FilterChip(
                    label: Text(cat),
                    selected: isSelected,
                    selectedColor: AppColors.primaryCyan.withValues(alpha: 0.2),
                    checkmarkColor: AppColors.primaryCyan,
                    labelStyle: TextStyle(
                      color: isSelected
                          ? AppColors.primaryCyan
                          : AppColors.textSecondary,
                      fontWeight:
                          isSelected ? FontWeight.bold : FontWeight.normal,
                    ),
                    backgroundColor: AppColors.surface,
                    onSelected: (_) => scanner.setCategory(cat),
                  ),
                );
              }).toList(),
            ),
          ),

          // Timeframe Bar
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            color: AppColors.surfaceLight,
            child: Row(
              children: [
                Expanded(
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: AppConfig.timeframes.map((tf) {
                        final isSelected = scanner.selectedTimeframe == tf;
                        return GestureDetector(
                          onTap: () => scanner.setTimeframe(tf),
                          child: Container(
                            margin: const EdgeInsets.only(right: 6),
                            padding: const EdgeInsets.symmetric(
                                horizontal: 9, vertical: 4),
                            decoration: BoxDecoration(
                              color: isSelected
                                  ? AppColors.primaryCyan
                                  : Colors.transparent,
                              borderRadius: BorderRadius.circular(6),
                            ),
                            child: Text(
                              tf,
                              style: TextStyle(
                                color: isSelected
                                    ? Colors.black
                                    : AppColors.textSecondary,
                                fontWeight: FontWeight.bold,
                                fontSize: 11.5,
                              ),
                            ),
                          ),
                        );
                      }).toList(),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  '${scanner.opportunities.length} Setups',
                  style: const TextStyle(
                      color: AppColors.textSecondary, fontSize: 11.5),
                ),
              ],
            ),
          ),

          // Smart Auto-Pilot & Capital Shield Control Bar
          Container(
            width: double.infinity,
            margin: const EdgeInsets.fromLTRB(12, 8, 12, 4),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(10),
              border: Border.all(
                color: _autopilotEnabled
                    ? AppColors.bullishGreen.withValues(alpha: 0.55)
                    : AppColors.border,
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(
                      Icons.auto_mode,
                      size: 16,
                      color: _autopilotEnabled
                          ? AppColors.bullishGreen
                          : AppColors.textSecondary,
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        _autopilotEnabled
                            ? 'AUTO-PILOT ON • Shield Active ($_autoOpenedCount)'
                            : 'AUTO-PILOT PAUSED • Manual Mode',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.bold,
                          color: _autopilotEnabled
                              ? AppColors.bullishGreen
                              : AppColors.textSecondary,
                        ),
                      ),
                    ),
                    SizedBox(
                      height: 26,
                      child: Switch(
                        value: _autopilotEnabled,
                        activeThumbColor: AppColors.bullishGreen,
                        materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        onChanged: _isAutopilotBusy ? null : _toggleAutopilot,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(
                      child: SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        child: Row(
                          children: [
                            for (final entry in const [
                              ['CONSERVATIVE', 'SAFE'],
                              ['BALANCED', 'SMART'],
                              ['ACTIVE', 'ACTIVE'],
                            ])
                              Padding(
                                padding: const EdgeInsets.only(right: 6),
                                child: ChoiceChip(
                                  label: Text(entry[1],
                                      style: const TextStyle(
                                          fontSize: 10,
                                          fontWeight: FontWeight.bold)),
                                  selected: _autopilotProfile == entry[0],
                                  selectedColor: AppColors.binanceGold
                                      .withValues(alpha: 0.25),
                                  backgroundColor: AppColors.surfaceLight,
                                  labelStyle: TextStyle(
                                    color: _autopilotProfile == entry[0]
                                        ? AppColors.binanceGold
                                        : AppColors.textSecondary,
                                  ),
                                  visualDensity: VisualDensity.compact,
                                  materialTapTargetSize:
                                      MaterialTapTargetSize.shrinkWrap,
                                  onSelected: _isAutopilotBusy
                                      ? null
                                      : (_) => _setAutopilotProfile(entry[0]),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    ElevatedButton(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: AppColors.binanceGold,
                        foregroundColor: Colors.black,
                        padding: const EdgeInsets.symmetric(
                            horizontal: 10, vertical: 6),
                        minimumSize: const Size(0, 28),
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      onPressed: _isAutopilotBusy ? null : _runAutopilotNow,
                      child: Text(
                        _isAutopilotBusy ? '...' : 'AUTO SCAN',
                        style: const TextStyle(
                            fontSize: 10.5, fontWeight: FontWeight.bold),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),

          if (scanner.errorMessage != null)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.fromLTRB(16, 4, 16, 8),
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: AppColors.bearishRed.withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(
                    color: AppColors.bearishRed.withValues(alpha: 0.45)),
              ),
              child: Row(
                children: [
                  const Icon(Icons.cloud_off,
                      color: AppColors.bearishRed, size: 18),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      scanner.errorMessage!,
                      style: const TextStyle(color: Colors.white, fontSize: 11),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  TextButton(
                    onPressed: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                            builder: (_) => const SettingsScreen()),
                      );
                    },
                    child: const Text('SETTINGS',
                        style: TextStyle(
                            color: AppColors.binanceGold,
                            fontWeight: FontWeight.bold,
                            fontSize: 11)),
                  ),
                ],
              ),
            ),

          // Opportunities Live Feed
          Expanded(
            child: scanner.isLoading
                ? const Center(
                    child:
                        CircularProgressIndicator(color: AppColors.primaryCyan))
                : scanner.opportunities.isEmpty
                    ? const Center(
                        child: Text(
                            'No qualified opportunities matching current filters.',
                            style: TextStyle(color: AppColors.textSecondary)),
                      )
                    : ListView.builder(
                        padding: const EdgeInsets.all(16),
                        itemCount: scanner.opportunities.length,
                        itemBuilder: (ctx, index) {
                          final opp = scanner.opportunities[index];
                          final isBuy = opp.direction == 'BUY';

                          return Card(
                            color: AppColors.surface,
                            margin: const EdgeInsets.only(bottom: 12),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(12),
                              side: BorderSide(
                                color: isBuy
                                    ? AppColors.bullishGreen
                                        .withValues(alpha: 0.3)
                                    : AppColors.bearishRed
                                        .withValues(alpha: 0.3),
                              ),
                            ),
                            child: Padding(
                              padding: const EdgeInsets.all(14),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Row(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.center,
                                    children: [
                                      ScoreBadge(score: opp.score, size: 42),
                                      const SizedBox(width: 10),
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            Row(
                                              children: [
                                                Flexible(
                                                  flex: 0,
                                                  child: Text(
                                                    opp.instrument,
                                                    maxLines: 1,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                    style: const TextStyle(
                                                        fontWeight:
                                                            FontWeight.bold,
                                                        fontSize: 15),
                                                  ),
                                                ),
                                                const SizedBox(width: 6),
                                                Container(
                                                  padding: const EdgeInsets
                                                      .symmetric(
                                                      horizontal: 6,
                                                      vertical: 2),
                                                  decoration: BoxDecoration(
                                                    color: isBuy
                                                        ? AppColors.bullishGreen
                                                        : AppColors.bearishRed,
                                                    borderRadius:
                                                        BorderRadius.circular(
                                                            4),
                                                  ),
                                                  child: Text(
                                                    opp.direction,
                                                    style: const TextStyle(
                                                        color: Colors.black,
                                                        fontWeight:
                                                            FontWeight.bold,
                                                        fontSize: 10.5),
                                                  ),
                                                ),
                                                const SizedBox(width: 6),
                                                Expanded(
                                                  child: Text(
                                                    '${opp.timeframe} • ${opp.strategyName}',
                                                    maxLines: 1,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                    style: const TextStyle(
                                                        color: AppColors
                                                            .textSecondary,
                                                        fontSize: 11.5),
                                                  ),
                                                ),
                                              ],
                                            ),
                                            const SizedBox(height: 4),
                                            Text(
                                              'Structure: ${opp.marketStructure}',
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                              style: const TextStyle(
                                                  color: AppColors.primaryCyan,
                                                  fontSize: 11.5),
                                            ),
                                          ],
                                        ),
                                      ),
                                      IconButton(
                                        padding: EdgeInsets.zero,
                                        constraints: const BoxConstraints(
                                            minWidth: 32, minHeight: 32),
                                        icon: const Icon(Icons.info_outline,
                                            size: 20,
                                            color: AppColors.textSecondary),
                                        onPressed: () =>
                                            _showScoreBreakdownDialog(
                                                context, opp),
                                        tooltip: 'Score breakdown',
                                      ),
                                    ],
                                  ),
                                  const Divider(
                                      color: AppColors.border, height: 18),
                                  Row(
                                    children: [
                                      _buildPricePill(
                                          'ENTRY', opp.entryPrice.toString()),
                                      _buildPricePill(
                                          'STOP LOSS', opp.stopLoss.toString(),
                                          color: AppColors.bearishRed),
                                      _buildPricePill('TAKE PROFIT',
                                          opp.takeProfit1.toString(),
                                          color: AppColors.bullishGreen),
                                      _buildPricePill(
                                          'R:R', '1:${opp.riskRewardRatio}'),
                                    ],
                                  ),
                                  if (!opp.isRealTime)
                                    const Padding(
                                      padding: EdgeInsets.only(top: 8),
                                      child: Row(
                                        children: [
                                          Icon(Icons.access_time,
                                              size: 12,
                                              color: AppColors.warningAmber),
                                          SizedBox(width: 4),
                                          Text('Delayed Feed Data',
                                              style: TextStyle(
                                                  color: AppColors.warningAmber,
                                                  fontSize: 11)),
                                        ],
                                      ),
                                    ),
                                  const SizedBox(height: 12),
                                  SizedBox(
                                    width: double.infinity,
                                    child: ElevatedButton.icon(
                                      onPressed: () =>
                                          _confirmAndTradeSetup(opp),
                                      style: ElevatedButton.styleFrom(
                                        backgroundColor: isBuy
                                            ? AppColors.bullishGreen
                                                .withValues(alpha: 0.18)
                                            : AppColors.bearishRed
                                                .withValues(alpha: 0.18),
                                        foregroundColor: isBuy
                                            ? AppColors.bullishGreen
                                            : AppColors.bearishRed,
                                        side: BorderSide(
                                          color: isBuy
                                              ? AppColors.bullishGreen
                                              : AppColors.bearishRed,
                                        ),
                                        padding: const EdgeInsets.symmetric(
                                            vertical: 10),
                                      ),
                                      icon: const Icon(Icons.bolt, size: 16),
                                      label: Text(
                                        'TRADE SETUP (${opp.direction} ${opp.instrument})',
                                        style: const TextStyle(
                                            fontWeight: FontWeight.bold,
                                            fontSize: 12),
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          );
                        },
                      ),
          ),
        ],
      ),
    );
  }

  Widget _buildPricePill(String title, String value, {Color? color}) {
    return Expanded(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 2),
        child: Column(
          children: [
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(title,
                  maxLines: 1,
                  style: const TextStyle(
                      color: AppColors.textMuted,
                      fontSize: 9.5,
                      fontWeight: FontWeight.bold)),
            ),
            const SizedBox(height: 2),
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(value,
                  maxLines: 1,
                  style: TextStyle(
                      color: color ?? Colors.white,
                      fontWeight: FontWeight.bold,
                      fontSize: 12.5)),
            ),
          ],
        ),
      ),
    );
  }
}
