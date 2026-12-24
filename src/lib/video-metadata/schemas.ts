import { z, ZodError } from "zod";
import { DomainError } from "./contracts";

export const credentialRefSchema = z.union([
  z.object({ userId: z.string().min(1) }).strict(),
  z
    .object({
      accessToken: z.string().min(1),
      refreshToken: z.string().min(1).optional(),
      tokenExpiry: z.number().int().positive().optional(),
      scope: z.string().min(1).optional(),
    })
    .strict(),
]);

export const videoMetadataItemSchema = z
  .object({
    videoId: z.string().min(1),
    title: z.string(),
    description: z.string(),
    publishedAt: z.string(),
  })
  .strict();

const transcriptSegmentSchema = z.object({
  start: z.number().finite().nonnegative(),
  end: z.number().finite().nonnegative(),
  text: z.string(),
}).strict().refine((segment) => segment.end >= segment.start, {
  message: "Segment end must be greater than or equal to start",
  path: ["end"],
});

export const transcriptResultSchema = z.discriminatedUnion("status", [
  z
    .object({
      status: z.literal("available"),
      text: z.string().min(1),
      language: z.string().min(1).optional(),
      source: z.enum(["captions", "local-whisper"]).optional(),
      segments: z.array(transcriptSegmentSchema).optional(),
    })
    .strict(),
  z
    .object({
      status: z.literal("unavailable"),
      reason: z.enum([
        "no-captions",
        "captions-not-downloadable",
        "permissions-insufficient",
        "rate-limited",
        "api-error",
        "unknown",
      ]),
      diagnostic: z
        .object({
          stage: z.enum(["captions-list", "captions-download", "public-video"]),
          errorCode: z.enum(["timeout", "process-error", "non-zero-exit", "malformed-output"]).optional(),
          httpStatus: z.number().int().min(100).max(599).optional(),
          apiReason: z.string().min(1).optional(),
          retriable: z.boolean().optional(),
        })
        .strict()
        .optional(),
    })
    .strict(),
  z
    .object({
      status: z.literal("unsupported"),
      reason: z.literal("provider-missing"),
    })
    .strict(),
]);

export const metadataDraftSchema = z
  .object({
    finalTitle: z.string().min(1),
    description: z.string().min(1),
    promptVersion: z.string().min(1),
  })
  .strict();

export const listVideosInputSchema = z
  .object({
    credentialRef: credentialRefSchema,
    channelId: z.string().min(1).optional(),
    maxResults: z.number().int().positive().max(50).optional(),
  })
  .strict();

export const listVideosOutputSchema = z.object({
  videos: z.array(videoMetadataItemSchema),
});

export const transcriptInputSchema = z
  .object({
    credentialRef: credentialRefSchema.optional(),
    videoId: z.string().min(1),
    provider: z.string().min(1).optional(),
  })
  .strict();

export const transcriptOutputSchema = z.object({
  transcript: transcriptResultSchema,
});

export const previewMetadataInputSchema = z
  .object({
    credentialRef: credentialRefSchema,
    videoId: z.string().min(1),
    editorialPrompt: z.string().min(1),
  })
  .strict();

export const previewMetadataOutputSchema = z
  .object({
    video: videoMetadataItemSchema,
    transcript: transcriptResultSchema,
    draft: metadataDraftSchema,
  })
  .strict();

const youtubeVideoIdSchema = z.string().regex(/^[A-Za-z0-9_-]{11}$/, "Invalid YouTube video ID");
const youtubeChannelIdSchema = z.string().regex(/^UC[A-Za-z0-9_-]{22}$/, "Invalid YouTube channel ID");

export const previewMetadataBatchInputSchema = z
  .object({
    credentialRef: credentialRefSchema,
    videoIds: z.array(youtubeVideoIdSchema).min(1).max(50),
    editorialPrompt: z.string().trim().min(1),
    /** Opt in to the public yt-dlp transcript fallback for every video of the batch (off by default). */
    publicTranscriptFallback: z.boolean().optional(),
  })
  .strict()
  .superRefine((value, context) => {
    if (new Set(value.videoIds).size !== value.videoIds.length) {
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["videoIds"],
        message: "Video IDs must be unique",
      });
    }
  });

export const previewMetadataBatchOutputSchema = z
  .object({ items: z.array(previewMetadataOutputSchema) })
  .strict();

const metadataConfirmationItemSchema = z
  .object({
    videoId: youtubeVideoIdSchema,
    proposedTitle: z.string().trim().min(1),
    proposedDescription: z.string().trim().min(1),
    baseline: z.object({
      title: z.string(),
      description: z.string(),
      localizations: z.record(z.string(), z.object({ title: z.string(), description: z.string() }).strict()),
    }).strict(),
  })
  .strict();

export const confirmMetadataBatchInputSchema = z
  .object({
    credentialRef: credentialRefSchema,
    items: z.array(metadataConfirmationItemSchema).min(1).max(50),
    expectedChannelId: youtubeChannelIdSchema,
    confirmed: z.literal(true),
  })
  .strict()
  .superRefine((value, context) => {
    if (new Set(value.items.map((item) => item.videoId)).size !== value.items.length) {
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["items"],
        message: "Video IDs must be unique",
      });
    }
  });

export const confirmMetadataBatchOutputSchema = z
  .object({
    confirmationId: z.string().regex(/^[a-f0-9]{64}$/),
    items: z.array(metadataConfirmationItemSchema).min(1).max(50),
    expectedChannelId: youtubeChannelIdSchema,
    confirmed: z.literal(true),
  })
  .strict();

export const executeMetadataBatchInputSchema = confirmMetadataBatchInputSchema.safeExtend({
  confirmationId: z.string().regex(/^[a-f0-9]{64}$/),
});

export const executeMetadataBatchOutputSchema = z.object({
  confirmationId: z.string().regex(/^[a-f0-9]{64}$/),
  expectedChannelId: youtubeChannelIdSchema,
  outcomes: z.array(z.discriminatedUnion("status", [
    z.object({ videoId: youtubeVideoIdSchema, status: z.literal("success") }).strict(),
    z.object({ videoId: youtubeVideoIdSchema, status: z.literal("provider-failure"), error: z.object({ code: z.string(), message: z.string() }).strict() }).strict(),
  ])).min(1),
}).strict();

export const applyMetadataInputSchema = z
  .object({
    credentialRef: credentialRefSchema,
    videoId: z.string().min(1),
    finalTitle: z.string().min(1),
    description: z.string().min(1),
    expectedChannelId: z.string().min(1).optional(),
    dryRun: z.boolean().optional().default(false),
  })
  .strict();

const snippetRecordSchema = z.record(z.string(), z.unknown());
const localeMetadataSchema = z
  .object({
    title: z.string(),
    description: z.string(),
  })
  .strict();

const localeMetadataMapSchema = z.record(z.string(), localeMetadataSchema);

const metadataLanguageSourceSchema = z.enum(["defaultLanguage", "existing-localization"]);

export const applyMetadataOutputSchema = z
  .object({
    dryRun: z.boolean(),
    videoId: z.string().min(1),
    targetLanguage: z.string().min(1),
    languageSource: metadataLanguageSourceSchema,
    snippet: z
      .object({
        before: snippetRecordSchema,
        proposed: snippetRecordSchema,
      })
      .strict(),
    localizations: z
      .object({
        before: localeMetadataMapSchema,
        proposed: localeMetadataMapSchema,
        affected: z
          .array(
            z
              .object({
                locale: z.string().min(1),
                before: localeMetadataSchema.nullable(),
                proposed: localeMetadataSchema,
                source: metadataLanguageSourceSchema,
              })
              .strict()
          )
          .min(1),
      })
      .strict(),
  })
  .strict();

export function formatZodError(error: ZodError) {
  return error.issues.map((issue) => ({
    path: issue.path.join("."),
    message: issue.message,
    code: issue.code,
  }));
}

export function parseWithSchema<T>(
  schema: z.ZodType<T>,
  payload: unknown,
  context: string
): T {
  const parsed = schema.safeParse(payload);
  if (!parsed.success) {
    throw new DomainError({
      code: "validation_failed",
      message: `Invalid ${context}`,
      details: formatZodError(parsed.error),
    });
  }

  return parsed.data;
}
