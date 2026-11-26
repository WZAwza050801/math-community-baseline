import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:path_provider/path_provider.dart';

/// Private, account-scoped pending reports. Never stores authentication tokens.
class ReportStore {
  ReportStore({Future<Directory> Function()? directory})
      : _directory = directory ?? getApplicationSupportDirectory;

  final Future<Directory> Function() _directory;

  Future<File> _file(String origin, String owner, int topicId, int postNumber) async {
    final base = await _directory();
    final folder = Directory('${base.path}${Platform.pathSeparator}pending-reports');
    await folder.create(recursive: true);
    final key = sha256.convert(utf8.encode(jsonEncode([origin, owner, topicId, postNumber])));
    return File('${folder.path}${Platform.pathSeparator}$key.json');
  }

  Future<Map<String, dynamic>?> load(String origin, String owner, int topicId, int postNumber) async {
    final file = await _file(origin, owner, topicId, postNumber);
    if (!await file.exists()) return null;
    final decoded = jsonDecode(await file.readAsString());
    if (decoded is! Map<String, dynamic> ||
        decoded['intentId'] is! String || (decoded['intentId'] as String).isEmpty ||
        !{'abuse', 'spam', 'unverified-batch'}.contains(decoded['ruleCode']) ||
        decoded['note'] is! String || (decoded['note'] as String).trim().isEmpty ||
        decoded['topicId'] != topicId || decoded['postNumber'] != postNumber) {
      throw const FormatException('待确认举报记录无效');
    }
    return decoded;
  }

  Future<void> save(String origin, String owner, int topicId, int postNumber, Map<String, dynamic> body) async {
    final file = await _file(origin, owner, topicId, postNumber);
    await file.create(exclusive: true);
    await file.writeAsString(jsonEncode(body), flush: true);
  }

  Future<void> clearIfMatches(String origin, String owner, int topicId, int postNumber, String intentId) async {
    final saved = await load(origin, owner, topicId, postNumber);
    if (saved?['intentId'] == intentId) {
      final file = await _file(origin, owner, topicId, postNumber);
      await file.delete();
    }
  }
}
