import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:flutter/foundation.dart';
import 'package:community_app/report_store.dart';
import 'package:community_app/reply_draft_store.dart';
import 'package:community_app/account_draft_store.dart';

typedef ApiSend = Future<Map<String, dynamic>> Function(
  String method,
  String path,
  Map<String, dynamic>? json,
  String? token,
);
typedef AttachmentFetch = Future<Uint8List> Function(String path, String mediaType);

class CommunityApi {
  CommunityApi({required this.origin, ApiSend? send, AttachmentFetch? fetchAttachment, ReportStore? reportStore, this.replyDraftStore, this.accountDraftStore,
      Duration requestTimeout = const Duration(seconds: 12)})
      : reportStore = reportStore ?? ReportStore(),
        _attachmentTransport = fetchAttachment ?? ((path, type) => _httpAttachment(origin, path, type, requestTimeout)),
        _transport = send ?? ((method, path, json, token) => _httpSend(origin, method, path, json, token, requestTimeout));

  final String origin;
  final ReportStore reportStore;
  final ReplyDraftStore? replyDraftStore;
  final AccountDraftStore? accountDraftStore;
  final ApiSend _transport;
  final AttachmentFetch _attachmentTransport;
  final ValueNotifier<int> sessionInvalidations = ValueNotifier<int>(0);
  String? token;
  Map<String, dynamic>? user;
  int _authOperation = 0;
  int _closureEpoch = 0;
  final Set<String> _closedAccounts = {};

  Future<Map<String, dynamic>> _send(String method, String path, Map<String, dynamic>? json, String? sentToken) async {
    final operation = _authOperation;
    try {
      return await _transport(method, path, json, sentToken);
    } on ApiException catch (error) {
      // Account closure also returns 401 for a wrong password, even with a valid session.
      if (error.status == 401 && sentToken != null && token == sentToken &&
          operation == _authOperation && path != '/api/v1/account/closure') {
        token = null;
        user = null;
        _authOperation++;
        sessionInvalidations.value++;
      }
      rethrow;
    }
  }

  bool accountClosedLocally(String? owner) => owner != null && _closedAccounts.contains(owner);

  Future<Map<String, dynamic>> getPublic(String path) {
    return _send('GET', path, null, null);
  }

  Future<Uint8List> getPublicAttachment(String path, String mediaType) async {
    if (!RegExp(r'^/api/v1/attachments/[A-Za-z0-9_-]{1,80}/content$').hasMatch(path) ||
        (mediaType != 'image/png' && mediaType != 'application/pdf')) {
      throw ApiException(0, '附件地址或类型无效。');
    }
    final bytes = await _attachmentTransport(path, mediaType);
    final signature = mediaType == 'image/png' ? const [137, 80, 78, 71, 13, 10, 26, 10] : const [37, 80, 68, 70, 45];
    if (bytes.length < signature.length || bytes.length > 2097152 ||
        !List.generate(signature.length, (i) => bytes[i] == signature[i]).every((ok) => ok)) {
      throw ApiException(0, '附件内容无法识别或超过大小限制。');
    }
    return bytes;
  }

  static Future<Uint8List> _httpAttachment(String origin, String path, String type, Duration timeout) async {
    final base = Uri.tryParse(origin);
    if (base == null || !base.hasAuthority || !['http', 'https'].contains(base.scheme) ||
        base.userInfo.isNotEmpty || base.hasQuery || base.hasFragment || (base.path.isNotEmpty && base.path != '/')) {
      throw ApiException(0, '网站地址无效。');
    }
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 2);
    Future<Uint8List> download() async {
      final req = await client.getUrl(base.resolve(path));
      req.followRedirects = false;
      req.headers.set(HttpHeaders.acceptHeader, type);
      final response = await req.close();
      if (response.statusCode != 200 || response.headers.contentType?.mimeType != type ||
          response.contentLength > 2097152) {
        throw ApiException(response.statusCode, '附件已撤下或无法读取。');
      }
      final builder = BytesBuilder(copy: false);
      await for (final part in response) {
        if (builder.length + part.length > 2097152) throw ApiException(0, '附件超过大小限制。');
        builder.add(part);
      }
      return builder.takeBytes();
    }
    try {
      return await download().timeout(timeout);
    } on ApiException {
      rethrow;
    } catch (_) {
      throw ApiException(0, '附件下载失败，请检查网络后重试。');
    } finally {
      client.close(force: true);
    }
  }

  Future<Map<String, dynamic>> previewContent(String source) {
    return _send('POST', '/api/v1/content/preview', {'sourceMarkdown': source}, null);
  }

  Future<Map<String, dynamic>> register({
    required String email,
    required String handle,
    required String nickname,
    required String password,
  }) {
    return _send('POST', '/api/v1/auth/register', {
      'email': email,
      'handle': handle,
      'nickname': nickname,
      'password': password,
    }, null);
  }

  Future<Map<String, dynamic>> login(String email, String password) async {
    final operation = ++_authOperation;
    final previousToken = token;
    final closureEpoch = _closureEpoch;
    final body = await _send('POST', '/api/v1/auth/login', {
      'email': email,
      'password': password,
    }, null);
    final nextToken = body['token'];
    final nextUser = body['user'];
    final owner = nextUser is Map<String, dynamic> ? nextUser['forumUserId'] : null;
    final validOwner = (owner is String && owner.trim().isNotEmpty) || (owner is int && owner > 0);
    if (nextToken is! String || nextToken.trim().isEmpty || nextUser is! Map<String, dynamic> ||
        !validOwner || (nextUser['nickname'] != null && nextUser['nickname'] is! String) ||
        (nextUser['bio'] != null && nextUser['bio'] is! String) ||
        (nextUser['researchAreas'] != null && nextUser['researchAreas'] is! List)) {
      throw ApiException(0, '登录结果无法确认，请重试。');
    }
    if (operation == _authOperation && token == previousToken) {
      token = nextToken;
      user = nextUser;
      if (closureEpoch == _closureEpoch) _closedAccounts.remove(owner.toString());
    }
    return body;
  }

  Future<Map<String, dynamic>> logout() async {
    final operation = ++_authOperation;
    final previousToken = token;
    final body = await _send('POST', '/api/v1/auth/logout', null, previousToken);
    if (body['ok'] != true || body['accountClosed'] != false) {
      throw ApiException(0, '退出结果尚未确认，请检查网络或重新登录后重试。');
    }
    if (operation == _authOperation && token == previousToken) {
      token = null;
      user = null;
    }
    return body;
  }

  Future<Map<String, dynamic>> createProof({
    required String title,
    required String sourceMarkdown,
    required String intentId,
    String communityId = 'number-theory',
    String? problemUid,
  }) {
    return _send('POST', '/api/v1/discussions', {
      'communityId': communityId,
      'title': title,
      'sourceMarkdown': sourceMarkdown,
      'problemUid': problemUid,
      'intentId': intentId,
    }, token);
  }

  Future<Map<String, dynamic>> submissionStatus({
    required String kind,
    required String intentId,
  }) {
    return getMine(
      '/api/v1/me/submissions/${Uri.encodeComponent(kind)}/${Uri.encodeComponent(intentId)}',
    );
  }

  Future<Map<String, dynamic>> getMyPosts() {
    return getMine('/api/v1/me/posts');
  }

  Future<Map<String, dynamic>> reviseTopic({
    required int topicId,
    required int expectedVersion,
    required String sourceMarkdown,
    required String intentId,
  }) {
    return _send('POST', '/api/v1/discussions/$topicId/revisions', {
      'sourceMarkdown': sourceMarkdown,
      'expectedVersion': expectedVersion,
      'intentId': intentId,
    }, token);
  }

  Future<Map<String, dynamic>> quoteFloor({
    required int topicId,
    required int postNumber,
    required String excerpt,
    required String sourceMarkdown,
    required String intentId,
  }) {
    return _send('POST', '/api/v1/discussions/$topicId/replies', {
      'sourceMarkdown': sourceMarkdown,
      'quoteRef': {
        'topicId': topicId,
        'postNumber': postNumber,
        'excerpt': excerpt,
      },
      'intentId': intentId,
    }, token);
  }

  Future<Map<String, dynamic>> getMine(String path) {
    return _send('GET', path, null, token);
  }

  Future<Map<String, dynamic>> updateProfile({
    required String nickname,
    required String bio,
    required List<String> researchAreas,
    required bool campusBadgeVisible,
  }) {
    return _send('PUT', '/api/v1/me', {
      'nickname': nickname,
      'bio': bio,
      'researchAreas': researchAreas,
      'campusBadgeVisible': campusBadgeVisible,
    }, token);
  }

  Future<Map<String, dynamic>> markNotificationRead(String notificationId) {
    return _send('POST', '/api/v1/me/notifications/${Uri.encodeComponent(notificationId)}/read', null, token);
  }

  Future<Map<String, dynamic>> blockUser(String handle) {
    return _send('PUT', '/api/v1/me/blocks/$handle', null, token);
  }

  Future<Map<String, dynamic>> unblockUser(String handle) {
    return _send('DELETE', '/api/v1/me/blocks/$handle', null, token);
  }

  Future<Map<String, dynamic>> closeAccount({
    required String email,
    required String password,
    required String confirmation,
    required String intentId,
  }) async {
    final operation = ++_authOperation;
    final previousToken = token;
    final closedOwner = user?['forumUserId']?.toString();
    final body = await _send('POST', '/api/v1/account/closure', {
      'email': email,
      'password': password,
      'confirmation': confirmation,
      'intentId': intentId,
    }, previousToken);
    if (body['closureId'] is! String || (body['closureId'] as String).trim().isEmpty) {
      throw ApiException(0, '注销结果尚未确认，请检查账号状态后再操作。');
    }
    if (closedOwner != null) {
      _closedAccounts.add(closedOwner);
      _closureEpoch++;
    }
    if (operation == _authOperation && token == previousToken) {
      token = null;
      user = null;
    }
    return body;
  }

  Future<Map<String, dynamic>> reportFloor({
    required int topicId,
    required int postNumber,
    required String note,
    required String intentId,
    String ruleCode = 'abuse',
  }) {
    return _send('POST', '/api/v1/reports', {
      'topicId': topicId,
      'postNumber': postNumber,
      'ruleCode': ruleCode,
      'note': note,
      'intentId': intentId,
    }, token);
  }

  Future<Map<String, dynamic>> likeFloor({
    required int topicId,
    required int postNumber,
    bool desired = true,
  }) {
    return _send('POST', '/api/v1/discussions/$topicId/posts/$postNumber/like', {
      'desired': desired,
    }, token);
  }

  Future<Map<String, dynamic>> decideReport({
    required String reportId,
    required String reason,
    required int expectedVersion,
    required String intentId,
    String action = 'uphold',
    int pointsDelta = -3,
  }) {
    return _send('POST', '/api/v1/staff/decisions', {
      'reportId': reportId,
      'action': action,
      'pointsDelta': pointsDelta,
      'reason': reason,
      'expectedVersion': expectedVersion,
      'intentId': intentId,
    }, token);
  }

  Future<Map<String, dynamic>> appeal({required String decisionId, required String reason}) {
    return _send('POST', '/api/v1/me/appeals', {
      'decisionId': decisionId,
      'reason': reason,
    }, token);
  }

  Future<Map<String, dynamic>> reviewAppeal({
    required String appealId,
    required String outcome,
    required String reason,
    required int expectedVersion,
    required String intentId,
  }) {
    return _send('POST', '/api/v1/staff/appeals/$appealId/decisions', {
      'outcome': outcome,
      'reason': reason,
      'expectedVersion': expectedVersion,
      'intentId': intentId,
    }, token);
  }

  static Future<Map<String, dynamic>> _httpSend(
    String origin,
    String method,
    String path,
    Map<String, dynamic>? jsonBody,
    String? token,
    Duration requestTimeout,
  ) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 2);
    Future<Map<String, dynamic>> send() async {
      final request = await client.openUrl(method, Uri.parse('$origin$path'));
      request.headers.set(HttpHeaders.acceptHeader, 'application/json');
      if (token != null) {
        request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
      }
      if (jsonBody != null) {
        final bytes = utf8.encode(jsonEncode(jsonBody));
        request.headers.set(HttpHeaders.contentTypeHeader, 'application/json; charset=utf-8');
        request.contentLength = bytes.length;
        request.add(bytes);
      } else if (method != 'GET' && method != 'HEAD') {
        request.contentLength = 0;
      }
      final response = await request.close();
      final text = await utf8.decodeStream(response);
      final decoded = text.isEmpty ? <String, dynamic>{} : jsonDecode(text);
      if (decoded is! Map<String, dynamic>) throw const FormatException('Expected an object');
      if (response.statusCode >= 400) {
        final error = decoded['error'];
        final message = error is Map ? error['message'] as String? : null;
        final code = error is Map ? error['code'] as String? : null;
        throw ApiException(response.statusCode, message ?? '请求失败', code: code);
      }
      return decoded;
    }
    try {
      return await send().timeout(requestTimeout);
    } on TimeoutException {
      throw ApiException(0, '连接超时，请检查网络后重试。');
    } on SocketException {
      throw ApiException(0, '无法连接网站，请检查网络后重试。');
    } on HttpException {
      throw ApiException(0, '网站连接中断，请稍后重试。');
    } on TlsException {
      throw ApiException(0, '无法安全连接网站，请稍后重试。');
    } on FormatException {
      throw ApiException(0, '网站返回的数据无法识别，请稍后重试。');
    } finally {
      client.close(force: true);
    }
  }
}

class ApiException implements Exception {
  ApiException(this.status, this.message, {this.code});

  final int status;
  final String message;
  final String? code;
}
