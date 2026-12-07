"""The GraphQL operations the site's own pages send, word for word.

Captured on 2026-12-05 from the page calls (the query text and the
variables each page sent). The news operations go to the news service,
the community one to the community service (yahoo_finance/fetch.py).
A function below returns the variables of one call: the page's own,
with the caller's values set.
"""
import copy

# the stories and videos of one ticker (the quote page's news list)
TICKER_NEWS_OPERATION = "FinancePolarisTickerListNews"
TICKER_NEWS_QUERY = """\
query FinancePolarisTickerListNews($listInput: LightyearListInput!, $clientContext: ClientContext!, $mlRecsInput: MLRecsInput!, $gqlContext: [GqlContext] = [], $imageResize: [ImageResizeInput!]! = [], $first: Int, $mlRecsFirst: Int, $after: String, $offset: Int, $includeRecsMeta: Boolean! = false) {
  lightyearList: financeTickerList(
    list_input: $listInput
    cc: $clientContext
    first: $first
  ) {
    ...HydratedLightyearListStoryVideoStreamPolarisWithPagination
  }
}
fragment ResizedResolutions on ImageResized {
  url
  height
  width
  transformLabel
}
fragment Image on Image {
  type: imgType
  originalUrl: url
  originalHeight: height
  originalWidth: width
  resolutions: resized(resizeInput: $imageResize) {
    ...ResizedResolutions
  }
}
fragment ContentAttributes on ContentAttributes {
  description
  summary
  pubDate: publishTime
  displayTime
  isHosted
  canonicalUrl
  clickthroughUrl(cc: $clientContext)
  provider {
    displayName
    url
    providerContentUrl
    providerId
  }
  thumbnail {
    ...Image
  }
  mabMeta {
    mabLogString
    gaMabLogString
  }
}
fragment FinanceStockTickers on Finance {
  stockTickers {
    symbol
    grade
  }
}
fragment StoryData on Story {
  id: uuid
  __typename
  title
  previewUrl(cc: $clientContext)
  isPremiumNews
  isLiveBlog
  embeddedLiveBlog {
    status
  }
  contentAttributes {
    ...ContentAttributes
  }
  finance {
    ...FinanceStockTickers
  }
}
fragment VideoData on Video {
  id: uuid
  __typename
  title
  duration
  previewUrl(cc: $clientContext)
  liveEventInfo {
    scheduledStartTime
    scheduledStopTime
    status
  }
  contentAttributes {
    ...ContentAttributes
  }
  finance {
    ...FinanceStockTickers
  }
}
fragment OutlinkData on Outlink {
  __typename
  uuid
  description
  displayTime
  headline
  url
  provider {
    displayName
    url
    providerContentUrl
    providerId
  }
  contentAttributes {
    thumbnail {
      ...Image
    }
  }
}
fragment HydratedAssetRefStoryOrVideo on AssetRef {
  __typename
  asset(gqlContext: $gqlContext) {
    __typename
    ... on Story {
      ...StoryData
    }
    ... on Video {
      ...VideoData
    }
    ... on Outlink {
      ...OutlinkData
    }
  }
}
fragment HydratedLightyearListStoryVideoStreamPolarisWithPagination on LightyearList {
  main: mlRecsStream(
    mlRecsInput: $mlRecsInput
    first: $mlRecsFirst
    after: $after
    offset: $offset
  ) {
    edges {
      node {
        ...HydratedAssetRefStoryOrVideo
      }
    }
    pagination: pageInfo {
      nextPage: hasNextPage
      endCursor
    }
    totalCount
    yRecsMeta @include(if: $includeRecsMeta)
  }
}
"""

_TICKER_NEWS_VARIABLES = {
 "after": None,
 "clientContext": {
  "device": "desktop",
  "lang": "en-US",
  "region": "US",
  "site": "finance"
 },
 "gqlContext": [
  {
   "listAlias": "list=finance-US-en-US-ticker-all"
  }
 ],
 "imageResize": [
  {
   "operations": [
    "resizefill_w168_h126",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "168x126|1|80"
  },
  {
   "operations": [
    "resizefill_w336_h252",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "168x126|2|80"
  }
 ],
 "listInput": {
  "disableDedupe": False,
  "enableBlockedContent": False,
  "enableQueryTimeLicenseCheck": True,
  "filterClientContext": False,
  "getFullList": True,
  "queryVariables": {
   "tickerSymbol": [
    "AAPL"
   ]
  },
  "slug": "list=finance-US-en-US-ticker-all"
 },
 "mlRecsFirst": 12,
 "mlRecsInput": {
  "count": 200,
  "instance": "FINANCE",
  "rankInput": {
   "financeQuoteNewsV2": {
    "aboutnessWeight": 0.05,
    "boostDurationHours": 16,
    "halfLifeHours": 24,
    "recencyWeight": 1,
    "tickerSymbol": [
     "AAPL"
    ]
   }
  }
 }
}

# the market news stream of the news page
HOME_NEWS_OPERATION = "FinancePolarisHomeNewsStream"
HOME_NEWS_QUERY = """\
query FinancePolarisHomeNewsStream($mlRecsInput: MLRecsInput!, $listInput: LightyearListInput!, $clientContext: ClientContext!, $imageResize: [ImageResizeInput!]! = [], $first: Int, $mlRecsFirst: Int, $after: String, $gqlContext: [GqlContext] = [], $includeRecsMeta: Boolean! = false) {
  lightyearList(list_input: $listInput, cc: $clientContext, first: $first) {
    main: mlRecsStream(
      mlRecsInput: $mlRecsInput
      first: $mlRecsFirst
      after: $after
      cc: $clientContext
    ) {
      edges {
        node {
          ...HydratedAssetRefStoryOrVideo
        }
      }
      pagination: pageInfo {
        nextPage: hasNextPage
        endCursor
      }
      totalCount
      yRecsMeta @include(if: $includeRecsMeta)
    }
  }
}
fragment ResizedResolutions on ImageResized {
  url
  height
  width
  transformLabel
}
fragment Image on Image {
  type: imgType
  originalUrl: url
  originalHeight: height
  originalWidth: width
  resolutions: resized(resizeInput: $imageResize) {
    ...ResizedResolutions
  }
}
fragment ContentAttributes on ContentAttributes {
  description
  summary
  pubDate: publishTime
  displayTime
  isHosted
  canonicalUrl
  clickthroughUrl(cc: $clientContext)
  provider {
    displayName
    url
    providerContentUrl
    providerId
  }
  thumbnail {
    ...Image
  }
  mabMeta {
    mabLogString
    gaMabLogString
  }
}
fragment FinanceStockTickers on Finance {
  stockTickers {
    symbol
    grade
  }
}
fragment StoryData on Story {
  id: uuid
  __typename
  title
  previewUrl(cc: $clientContext)
  isPremiumNews
  isLiveBlog
  embeddedLiveBlog {
    status
  }
  contentAttributes {
    ...ContentAttributes
  }
  finance {
    ...FinanceStockTickers
  }
}
fragment VideoData on Video {
  id: uuid
  __typename
  title
  duration
  previewUrl(cc: $clientContext)
  liveEventInfo {
    scheduledStartTime
    scheduledStopTime
    status
  }
  contentAttributes {
    ...ContentAttributes
  }
  finance {
    ...FinanceStockTickers
  }
}
fragment OutlinkData on Outlink {
  __typename
  uuid
  description
  displayTime
  headline
  url
  provider {
    displayName
    url
    providerContentUrl
    providerId
  }
  contentAttributes {
    thumbnail {
      ...Image
    }
  }
}
fragment HydratedAssetRefStoryOrVideo on AssetRef {
  __typename
  asset(gqlContext: $gqlContext) {
    __typename
    ... on Story {
      ...StoryData
    }
    ... on Video {
      ...VideoData
    }
    ... on Outlink {
      ...OutlinkData
    }
  }
}
"""

_HOME_NEWS_VARIABLES = {
 "after": None,
 "clientContext": {
  "device": "desktop",
  "lang": "en-US",
  "region": "US",
  "site": "finance"
 },
 "first": 4000,
 "gqlContext": [
  {
   "listId": "75ed4335-522c-47af-ac54-353b3c334e6c"
  }
 ],
 "imageResize": [
  {
   "operations": [
    "resizefill_w194_h109",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "194x109|1|80"
  },
  {
   "operations": [
    "resizefill_w388_h218",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "194x109|2|80"
  }
 ],
 "listInput": {
  "disableDedupe": False,
  "enableBlockedContent": False,
  "enableQueryTimeLicenseCheck": True,
  "filterClientContext": True,
  "uuid": "75ed4335-522c-47af-ac54-353b3c334e6c"
 },
 "mlRecsFirst": 8,
 "mlRecsInput": {
  "count": 100,
  "instance": "FINANCE",
  "rankInput": {
   "financePersonalizedStream": {}
  },
  "refinements": {
   "deduplication": {
    "exactMatch": [
     "HEADLINE"
    ],
    "similarityDedup": {
     "upperSimilarityThreshold": 0.9
    }
   }
  }
 }
}

# one article in full, by its slug
ARTICLE_OPERATION = "GetFinanceArticleContent"
ARTICLE_QUERY = """\
query GetFinanceArticleContent($commerceContextInput: CommerceClientContextInput! = {pageId: 
"1p-autolink"}, $clientContext: ClientContext!, $commerceClientContextInput: CommerceCreditCardEntityContextInput!, $lookup: AssetLookupInput!, $authorImageResize: [ImageResizeInput!]! = [], $liveBlogAuthorImageResize: [ImageResizeInput!]! = [], $bodyImageResize: [ImageResizeInput!]! = [], $coverImageResize: [ImageResizeInput!]! = [], $providerImageResize: [ImageResizeInput!]! = [], $shareImageResize: [ImageResizeInput!]! = [], $seoSchemaImageResize: [ImageResizeInput!]! = [], $slideshowImageResize: [ImageResizeInput!]! = [], $videoThumbnailImageResize: [ImageResizeInput!]! = [], $includeVideoTranscript: Boolean! = false, $useSchemaOrg: Boolean! = false) {
  assetLookup(cc: $clientContext, lookup: $lookup) {
    ...FinanceArticleLookupContent
    asset @include(if: $includeVideoTranscript) {
      ... on Video {
        contentAttributes {
          vocabularies(vocabs: [
"yahoo-finance:video-transcripts"])
        }
      }
    }
    redirect {
      internalStatusCode
      latestSlug
      targetId
      redirectRequestUUID
      url
    }
  }
}
fragment FinanceCreditCardData on CBodyItem {
  asset {
    __typename
    ... on CommerceCreditCardCompareModule {
      cards {
        cardId
        attributes {
          key
          type
        }
        creditCardDetails(input: $commerceClientContextInput) {
          aprs {
            displayText
            periodType
            type
          }
          displayFlags {
            isLearnMoreLink
            linkToRatesAndFees
          }
          fees {
            displayText
            type
          }
          financeRating
          images
          otherUrls {
            ratesAndFeesUrl
          }
          providerAffiliateUrl
          rewardsBullets
          rewards {
            signUpBonus
          }
          otherBenefits {
            title
            description
          }
          sourceId
          title
        }
      }
    }
    ... on CommerceCreditCardOfferComparisonModule {
      __typename
      cards {
        cardId
        cons
        creditCardDetails(input: $commerceClientContextInput) {
          aprs {
            displayText
            name
            periodType
            type
          }
          displayFlags {
            isLearnMoreLink
            linkToRatesAndFees
          }
          fees {
            displayText
            name
            type
          }
          financeRating
          id
          images
          issuer
          otherBenefits {
            description
          }
          otherUrls {
            ratesAndFeesUrl
          }
          provider
          providerAffiliateUrl
          rewardsBullets
          rewards {
            signUpBonus
          }
          sourceId
          title
        }
        isProsAndConsEnabled
        primaryFields
        pros
        secondaryFields
        subHeading
      }
      columnHeaders
      contentUuid
    }
    ... on CommerceCreditCardModule {
      attributes {
        key
        type
      }
      benefits
      callout
      cardType
      commerceSiteId
      cons
      contentUuid
      creditCard(input: $commerceClientContextInput) {
        aprs {
          displayText
          name
          periodType
          type
        }
        customizedData {
          bullets
          cardBenefits
          columnsOverwriteForEditor
          isMonetized
        }
        displayFlags {
          applyNow
          isLearnMoreLink
          linkToRatesAndFees
        }
        fees {
          displayText
          name
          type
        }
        financeCardTypes
        financeRating
        id
        images
        isBusinessCard
        issuer
        network
        otherBenefits {
          description
          title
        }
        otherCardInformation
        otherUrls {
          ratesAndFeesUrl
        }
        provider
        providerAffiliateUrl
        recommendedCreditScore
        rewards {
          rewardGroup {
            categoryDiscount
            merchantDiscount
            merchantMultiplier
          }
          signUpBonus
        }
        rewardsBullets
        sourceId
        title
      }
      creditCardId
      editorialBlock {
        content {
          text
          type
        }
      }
      editorialHeadline
      editorialInput {
        body
        cardType
        cons
        headline
        imageSource
        issuer
        network
        pros
        subhead
      }
      editorialSubhead
      editorialText
      features
      image {
        altText
        credit
        height
        url
        width
      }
      issuer
      manualEntry
      moduleStyle
      monetize
      network
      originalUrl
      pros
      rating
    }
  }
}
fragment CPResizedResolutions on ImageResized {
  height
  transformLabel
  url
  width
}
fragment BodyBlocks on ContentPage {
  bodyBlocks: body {
    ...FinanceCreditCardData
    attribs
    nodeId
    parentNodeId
    text
    type
    ... on CommerceCBodyItem {
      attrs: commerceAttrs(input: $commerceContextInput)
      legacyAttrs: attrs
    }
    ... on CommonCBodyItem {
      attrs
    }
    asset {
      ... on Image {
        altText
        caption
        captionBody {
          nodeId
          parentNodeId
          text
          type
          ... on CommerceCBodyItem {
            attrs: commerceAttrs(input: $commerceContextInput)
          }
          ... on CommonCBodyItem {
            attrs
          }
        }
        credit
        height
        url
        width
        resized(resizeInput: $bodyImageResize) {
          ...CPResizedResolutions
        }
      }
      ... on Video {
        uuid
        contentAttributes {
          thumbnail {
            url
          }
        }
      }
    }
    hydratedAsset {
      ... on AssetError {
        message
        asset_uuid
      }
      ... on LiveBlog {
        uuid
        posts(live_blog_input: {count: 20, fetchBy: older}) {
          edges {
            node {
              uuid
              headline
              isFeatured
              contentList {
                content
                type
              }
              pubDateInfo {
                format
                iso
                timestamp
                utc
              }
              lastModifiedTimeInfo {
                format
                iso
                timestamp
                utc
              }
              authors {
                uuid
                displayName
                slug
                assetAttributes {
                  images {
                    url
                    width
                    height
                    resolutions: resized(resizeInput: $liveBlogAuthorImageResize) {
                      ...CPResizedResolutions
                    }
                  }
                }
              }
              cBlocks {
                type
                subtype
                text
                attribs
                nodeId
                parentNodeId
                ... on CommerceCBodyItem {
                  attrs: commerceAttrs(input: $commerceContextInput)
                }
                ... on CommonCBodyItem {
                  attrs
                }
                items {
                  markup
                }
                hydratedAsset {
                  ... on Image {
                    __typename
                    url
                    width
                    height
                    altText
                    caption
                    captionBody {
                      nodeId
                      parentNodeId
                      text
                      type
                      ... on CommerceCBodyItem {
                        attrs: commerceAttrs(input: $commerceContextInput)
                      }
                      ... on CommonCBodyItem {
                        attrs
                      }
                    }
                    credit
                    resized(resizeInput: $bodyImageResize) {
                      ...CPResizedResolutions
                    }
                  }
                }
              }
            }
            pinned
            shared
            deleted
          }
          liveBlogPageInfo {
            paginationFirstUuid
            paginationLastUuid
            totalCount
          }
        }
      }
    }
  }
}
fragment SchemaOrgImage on ImageSchema {
  type
  image {
    url
    width
    height
  }
}
fragment SchemaOrgPublisher on PublisherSchema {
  type
  name
  alternateName
  url
  logo {
    ...SchemaOrgImage
  }
}
fragment SchemaOrgAuthor on AuthorSchema {
  type
  id
  name
  url
  jobTitle
  logo {
    ...SchemaOrgImage
  }
}
fragment SchemaOrgSeoImage on ImageSchema {
  image {
    resized(resizeInput: $seoSchemaImageResize) {
      url
      width
      height
    }
  }
}
fragment FinanceContentPageData on ContentPage {
  __typename
  adMeta(cc: $clientContext) {
    ctopIds
    hashtag
    rs
    site
    wikiIds
  }
  attribution {
    authors {
      alias
      description
      id
      logo {
        original {
          height
          url
          width
        }
        resolutions: original {
          resized(resizeInput: $authorImageResize) {
            ...CPResizedResolutions
          }
        }
      }
      name
      social {
        xTwitterId
      }
      title
    }
    brand {
      brandId
    }
    provider {
      darkLogo {
        original {
          height
          url
          width
        }
        resolutions: original {
          resized(resizeInput: $providerImageResize) {
            ...CPResizedResolutions
          }
        }
      }
      hllogo {
        original {
          height
          url
          width
        }
        resolutions: original {
          resized(resizeInput: $providerImageResize) {
            ...CPResizedResolutions
          }
        }
      }
      lightlogo {
        original {
          height
          url
          width
        }
        resolutions: original {
          resized(resizeInput: $providerImageResize) {
            ...CPResizedResolutions
          }
        }
      }
      logo {
        original {
          height
          url
          width
        }
        resolutions: original {
          resized(resizeInput: $providerImageResize) {
            ...CPResizedResolutions
          }
        }
      }
      name
      providerId
      url {
        external
        link
      }
    }
  }
  canonicalSite
  categoryLabel
  commentsAllowed
  commerce
  commerceArticleType
  contentCover {
    enableLead
    asset {
      __typename
      ... on Image {
        caption
        captionBody {
          nodeId
          parentNodeId
          text
          type
          ... on CommerceCBodyItem {
            attrs: commerceAttrs(input: $commerceContextInput)
          }
          ... on CommonCBodyItem {
            attrs
          }
        }
        credit
        url
        width
        height
        resized(resizeInput: $coverImageResize) {
          ...CPResizedResolutions
        }
      }
      ... on Video {
        uuid
        contentAttributes {
          thumbnail {
            url
            width
            height
            resized(resizeInput: $videoThumbnailImageResize) {
              url
            }
          }
        }
      }
      ... on Slideshow {
        photos {
          caption
          captionBody {
            nodeId
            parentNodeId
            text
            type
            ... on CommerceCBodyItem {
              attrs: commerceAttrs(input: $commerceContextInput)
            }
            ... on CommonCBodyItem {
              attrs
            }
          }
          url
          width
          height
          resized(resizeInput: $slideshowImageResize) {
            ...CPResizedResolutions
          }
        }
      }
    }
  }
  contentI13n {
    _vuid
    pct
    type
    uuid
    videoPosition
  }
  contentIdentifiers {
    hostedType
    isSeamlessBypass
    readMoreList
  }
  contentImages {
    heroModule {
      headlinePosition
      type
    }
    shareImage: thumbnail {
      resized(resizeInput: $shareImageResize) {
        height
        url
        width
      }
    }
  }
  contentSummaries {
    summary
  }
  contentTags {
    normalizedTags
  }
  contentType
  dates {
    displayDate {
      format
      iso
      utc
    }
    modifiedDate {
      format
      iso
      utc
    }
    modifiedDateIsGreater
    publishDate {
      format
      iso
      utc
    }
  }
  liveBlogUpdatedTime {
    format
    iso
    timestamp
    utc
  }
  entities {
    score
    term
    text
  }
  isOpinion
  readTime
  seoMeta {
    canonicalUrl
    clickThroughUrl
    keywords
    previewLink
    providerContentUrl
    searchNoIndex
    seoTitle
    socialHeadline
    subheadline
    title
  }
  seoSchema @skip(if: $useSchemaOrg)
  schemaOrg @include(if: $useSchemaOrg) {
    default {
      context
      type
      articleSection
      headline
      datePublished
      dateModified
      mainEntityOfPage
      keywords
      description
      publisher {
        ...SchemaOrgPublisher
      }
      author {
        ...SchemaOrgAuthor
      }
      creator {
        ...SchemaOrgAuthor
      }
      provider {
        type
        name
        url
        logo {
          ...SchemaOrgImage
        }
      }
      image {
        ...SchemaOrgImage
        ...SchemaOrgSeoImage
      }
      thumbnail {
        url
      }
    }
    video {
      context
      type
      name
      description
      duration
      thumbnail {
        url
      }
      contentUrl
      embedUrl
      identifier
      uploadDate
      publication {
        type
        isLiveBroadcast
        startDate
        endDate
      }
    }
    liveBlog {
      context
      type
      url
      description
      headline
      datePublished
      articleBody
      coverageStartTime
      coverageEndTime
      mainEntityOfPage {
        type
        id
      }
      author {
        ...SchemaOrgAuthor
      }
      image {
        ...SchemaOrgImage
        ...SchemaOrgSeoImage
      }
      liveBlogUpdate {
        type
        datePublished
        headline
        articleBody
        publisher {
          ...SchemaOrgPublisher
        }
        author {
          ...SchemaOrgAuthor
        }
      }
    }
  }
  siteSections {
    sectionContentCategoryPath
    sectionItems {
      sectionFrontURL
      sectionName
      sectionPath
    }
  }
  liveBlog
}
fragment FinanceArticleLookupContent on AssetLookupResult {
  statusCode
  asset {
    ... on AssetError {
      message
      asset_uuid
    }
    ... on Story {
      __typename
      contentAttributes {
        tags {
          value
        }
      }
      finance {
        stockTickers {
          symbol
        }
      }
      isPremiumNews
      previewUrl(cc: $clientContext)
      seoTitle
      title
      uuid
    }
    ... on Video {
      __typename
      contentAttributes {
        tags {
          value
        }
      }
      finance {
        stockTickers {
          symbol
        }
      }
      previewUrl(cc: $clientContext)
      seoTitle
      title
      uuid
    }
  }
  contentPage {
    ... on AssetError {
      message
      asset_uuid
    }
    ... on ContentPage {
      ...BodyBlocks
      ...FinanceContentPageData
    }
  }
}
"""

_ARTICLE_VARIABLES = {
 "authorImageResize": [
  {
   "operations": [
    "resizefill_w80_h80",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "80x80|1|80"
  }
 ],
 "bodyImageResize": [
  {
   "operations": [
    "resizefit_w1200",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized"
  },
  {
   "operations": [
    "resizefit_w960",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized_legacy"
  }
 ],
 "clientContext": {
  "device": "desktop",
  "lang": "en-US",
  "region": "US",
  "site": "finance"
 },
 "commerceClientContextInput": {
  "countryCode": "US",
  "lang": "en-US",
  "pageId": "1p-autolink",
  "siteId": "us-finance"
 },
 "coverImageResize": [
  {
   "operations": [
    "resizefit_w1200",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized"
  },
  {
   "operations": [
    "resizefit_w960",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized_legacy"
  }
 ],
 "liveBlogAuthorImageResize": [
  {
   "operations": [
    "resizefill_w40_h40",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "40x40"
  }
 ],
 "lookup": {
  "contentPageInput": {
   "appendCDSMetadata": True,
   "bodyImageToCover": False,
   "measurementId": "G-YD9K1W9DLN",
   "spaceId": "1183300002"
  },
  "slug": "shadow=trump-says-tsmc-close-100-215918948"
 },
 "providerImageResize": [
  {
   "operations": [
    "resizefill_h48",
    "quality_100",
    "format_webp"
   ],
   "transformLabel": "resized"
  }
 ],
 "seoSchemaImageResize": [
  {
   "operations": [
    "resizefill_w1200",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized"
  }
 ],
 "shareImageResize": [
  {
   "operations": [
    "resizefill_w1200",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized"
  }
 ],
 "slideshowImageResize": [
  {
   "maxScalingFactor": 1,
   "operations": [
    "resizefill_w960",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized"
  },
  {
   "operations": [
    "resizefit_w160_h100",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "thumbnail"
  }
 ],
 "useSchemaOrg": True,
 "videoThumbnailImageResize": [
  {
   "operations": [
    "resizefit_w640",
    "quality_80",
    "format_webp"
   ],
   "transformLabel": "resized"
  }
 ]
}

# the posts of one community board
COMMUNITY_OPERATION = "GetContentByAssociatedContentId"
COMMUNITY_QUERY = """\
query GetContentByAssociatedContentId($contentId: String!, $sortOrder: SortOrder, $first: Int!, $after: Cursor, $postUuid: UUID!, $includePost: Boolean!) {
  getContentByAssociatedContentId(contentId: $contentId, sortOrder: $sortOrder) {
    contentUuid
    newFeed(first: $first, after: $after) {
      ...Feed
      __typename
    }
    __typename
  }
  ... on Query @include(if: $includePost) {
    getPost(uuid: $postUuid) {
      ...FeedPost
      __typename
    }
    __typename
  }
}
fragment PageInfo on PageInfo {
  endCursor
  hasNextPage
  __typename
}
fragment BasePrice on Prices {
  last {
    close
    timestamp
    __typename
  }
  reference {
    close
    timestamp
    __typename
  }
  __typename
}
fragment AssetOneWeek on Asset {
  name
  symbol
  currency
  prices(period: ONE_WEEK) {
    ...BasePrice
    __typename
  }
  __typename
}
fragment BaseUser on User {
  uuid
  isMuted
  followerAssets
  profile {
    uuid
    username
    name
    picture
    private
    badges
    bio
    website
    creator
    investorIdentity
    acceptedTerms
    __typename
  }
  __typename
}
fragment UserWithRelationships on User {
  ...BaseUser
  relationships {
    backRelationship
    relationship
    __typename
  }
  __typename
}
fragment BaseUpvotes on Votes {
  myVote
  upvoteCount
  upvoteAum
  __typename
}
fragment BaseTrade on Trade {
  uuid
  contentType
  tradeDate
  tradePrice
  tradeType
  asset {
    ...AssetOneWeek
    __typename
  }
  user {
    ...UserWithRelationships
    __typename
  }
  votes {
    ...BaseUpvotes
    __typename
  }
  __typename
}
fragment BaseComment on Comment {
  __typename
  body
  createdAt
  updatedAt
  clientRequestId
  contentType
  uuid
  archivedAt
  appealed
  status
  isMutedByViewer
  parentComment {
    uuid
    __typename
  }
  rootContent {
    ... on Content {
      contentType
      uuid
      __typename
    }
    ... on Post {
      associatedContentUuid
      associatedContent {
        __typename
      }
      __typename
    }
    __typename
  }
  user {
    ...UserWithRelationships
    __typename
  }
  votes {
    ...BaseUpvotes
    __typename
  }
}
fragment CommentEdge on CommentEdge {
  uuid
  cursor
  node {
    ...BaseComment
    comments(first: 0, after: null) {
      count
      pageInfo {
        ...PageInfo
        __typename
      }
      edges {
        uuid
        cursor
        node {
          ...BaseComment
          __typename
        }
        __typename
      }
      __typename
    }
    __typename
  }
  __typename
}
fragment Comments on Comments {
  count
  pageInfo {
    ...PageInfo
    __typename
  }
  edges {
    ...CommentEdge
    __typename
  }
  __typename
}
fragment FeedTrade on Trade {
  ...BaseTrade
  comments(first: 1, after: null) {
    ...Comments
    __typename
  }
  __typename
}
fragment BasePost on Post {
  archivedAt
  associatedContentUuid
  body
  createdAt
  publishedAt
  updatedAt
  uuid
  clientRequestId
  contentType
  user {
    ...UserWithRelationships
    __typename
  }
  votes {
    ...BaseUpvotes
    __typename
  }
  associatedContent {
    __typename
    ... on QuoteSummaryPage {
      symbol
      url
      __typename
    }
  }
  __typename
}
fragment FeedPost on Post {
  ...BasePost
  comments(first: 1, after: null) {
    ...Comments
    __typename
  }
  __typename
}
fragment FeedComment on Comment {
  ...BaseComment
  comments(first: 1, after: null) {
    ...Comments
    __typename
  }
  __typename
}
fragment Feed on Feed {
  __typename
  pageInfo {
    ...PageInfo
    __typename
  }
  edges {
    cursor
    node {
      uuid
      contentType
      ...FeedTrade
      ...FeedPost
      ...FeedComment
      __typename
    }
    __typename
  }
}
"""

_COMMUNITY_VARIABLES = {
 "after": None,
 "contentId": "finmb_24937",
 "first": 10,
 "includePost": False,
 "postUuid": "00000000-0000-0000-0000-000000000000",
 "sortOrder": "TIME_DESC"
}


def ticker_news_variables(symbol, first, after=None):
    """`first` stories of a ticker (the service ranks at most 200), from the
    start or from the cursor `after`."""
    v = copy.deepcopy(_TICKER_NEWS_VARIABLES)
    v["listInput"]["queryVariables"]["tickerSymbol"] = [symbol]
    v["mlRecsInput"]["rankInput"]["financeQuoteNewsV2"]["tickerSymbol"] = [symbol]
    v["mlRecsFirst"] = first
    v["after"] = after
    return v


def home_news_variables(first, after=None):
    """`first` stories of the market news stream (it ranks at most 100), from
    the start or from the cursor `after`."""
    v = copy.deepcopy(_HOME_NEWS_VARIABLES)
    v["mlRecsFirst"] = first
    v["after"] = after
    return v


def article_variables(slug):
    v = copy.deepcopy(_ARTICLE_VARIABLES)
    v["lookup"]["slug"] = "shadow=" + slug
    return v


def community_variables(board_id, first, sort_order):
    v = copy.deepcopy(_COMMUNITY_VARIABLES)
    v.update({"contentId": board_id, "first": first, "sortOrder": sort_order, "after": None})
    return v
