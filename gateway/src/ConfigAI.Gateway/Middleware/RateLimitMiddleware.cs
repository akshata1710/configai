using StackExchange.Redis;
using System.Net;

namespace ConfigAI.Gateway.Middleware;

/// <summary>
/// Redis sliding window rate limiter.
/// 60 requests/minute per user (by JWT sub) or by IP for unauthenticated requests.
/// </summary>
public class RateLimitMiddleware
{
    private readonly RequestDelegate _next;
    private readonly IConnectionMultiplexer _redis;
    private const int RequestsPerMinute = 60;

    public RateLimitMiddleware(RequestDelegate next, IConnectionMultiplexer redis)
    {
        _next  = next;
        _redis = redis;
    }

    public async Task InvokeAsync(HttpContext context)
    {
        // Skip rate limiting for health checks
        if (context.Request.Path.StartsWithSegments("/health"))
        {
            await _next(context);
            return;
        }

        var key      = GetRateLimitKey(context);
        var db       = _redis.GetDatabase();
        var now      = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        var window   = 60_000L; // 1 minute in ms
        var redisKey = $"ratelimit:{key}";

        // Sliding window: remove timestamps outside the window, count remaining
        var pipe = db.CreateTransaction();
        _ = pipe.SortedSetRemoveRangeByScoreAsync(redisKey, 0, now - window);
        var countTask = pipe.SortedSetLengthAsync(redisKey);
        _ = pipe.SortedSetAddAsync(redisKey, now.ToString(), now);
        _ = pipe.KeyExpireAsync(redisKey, TimeSpan.FromMinutes(2));
        await pipe.ExecuteAsync();

        var count = await countTask;

        context.Response.Headers["X-RateLimit-Limit"]     = RequestsPerMinute.ToString();
        context.Response.Headers["X-RateLimit-Remaining"] = Math.Max(0, RequestsPerMinute - count).ToString();

        if (count >= RequestsPerMinute)
        {
            context.Response.StatusCode = (int)HttpStatusCode.TooManyRequests;
            context.Response.Headers["Retry-After"] = "60";
            await context.Response.WriteAsJsonAsync(new
            {
                error   = "Rate limit exceeded",
                message = $"Maximum {RequestsPerMinute} requests per minute",
            });
            return;
        }

        await _next(context);
    }

    private static string GetRateLimitKey(HttpContext context)
    {
        // Prefer user ID from JWT claim over IP
        var userId = context.User?.FindFirst("sub")?.Value;
        if (!string.IsNullOrEmpty(userId)) return $"user:{userId}";

        var ip = context.Connection.RemoteIpAddress?.ToString() ?? "unknown";
        return $"ip:{ip}";
    }
}
