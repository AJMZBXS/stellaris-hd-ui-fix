# HD UI Text: sharper magnification for UI sprites (icons, frames, buttons).
# The vanilla shaders stretch 1x textures with a bilinear filter on straight alpha, which blurs edges and mixes the
# colour hidden in transparent texels into outlines. Here slanted edges use a direction-adaptive kernel (EASU of
# AMD FidelityFX Super Resolution 1, MIT licence), straight lines and corners a cubic one; the result is sharpened
# against a local average and limited to the four nearest texels, all on premultiplied colour.
# Sprites that are not magnified are left exactly as they were.
# Icons that carry a picture of twice the size (made by tools/hdicons.py) are drawn from that one instead, see HdBig.
# The part between the two HD_SPRITE_CORE lines also goes into text.fxh (tools/hdshader.py), for the icons inside texts.
#
# Speed matters on weak graphics cards, where the interface is most of the work. Two thirds of it are plain or empty: HdDraw asks for all it
# needs to see that at once and leaves with a single jump. Measure changes with tools/test/shade.py.
PixelShader =
{
	Code
	[[
	#ifndef HD_SPRITE_CORE
	#define HD_SPRITE_CORE
	#ifdef PDX_DIRECTX_11
		static const float HD_SPRITE_SHARPNESS = 0.35;
		static const float HD_SPRITE_CUBIC = 0.5;
		static const float HD_SPRITE_ALIKE = 0.03;		// texels that differ less than this need no better filter; below that nothing is sharpened either

		// premultiplied colour of a texel
		float4 HdTexel( in sampler2D Tex, int2 vPos, int2 vLo, int2 vHi )
		{
			float4 c = Tex._Texture.Load( int3( clamp( vPos, vLo, vHi ), 0 ) );
			return float4( c.rgb * c.a, c.a );
		}

		float HdLuma( float4 c )
		{
			return dot( c, float4( 0.5, 1.0, 0.5, 0.7 ) );
		}

		float HdMost( float4 c )
		{
			return max( max( c.r, c.g ), max( c.b, c.a ) );
		}

		// premultiplied colour -> what the game blends with; vElse: the colour where nothing is
		float4 HdStraight( float4 c, float3 vElse )
		{
			return float4( c.a > 0.002 ? c.rgb / c.a : vElse, c.a );
		}

		// weights of EASU; d: squared distances
		float4 HdTap( float4 d, float vLob )
		{
			d = min( d, 1.0 / vLob );
			float4 wb = 0.5 * d - 1.25;
			float4 wa = vLob * d - 1.0;
			return ( wb * wb - 0.5625 ) * ( wa * wa );
		}

		// Weights of four texels in a row (or column), f: place between the middle two. k: cubic, for straight lines; w: B-spline, for the local average
		void HdWeights( float f, out float4 k, out float4 w )
		{
			float g = 1.0 - f;
			k.x = -HD_SPRITE_CUBIC * f * g * g;
			k.w = -HD_SPRITE_CUBIC * f * g * f;
			k.y = ( ( 2.0 - HD_SPRITE_CUBIC ) * f + HD_SPRITE_CUBIC - 3.0 ) * f * f + 1.0;
			k.z = 1.0 - k.x - k.y - k.w;
			w.x = g * g * g / 6.0;
			w.w = f * f * f / 6.0;
			w.y = ( 0.5 * f - 1.0 ) * f * f + 2.0 / 3.0;
			w.z = 1.0 - w.x - w.y - w.w;
		}

		// Adds four texels in a row, weighted, to the result and to the local average. Half precision is enough here and in HdBig, and needs less room:
		// a landscape would take an eighth longer without it
		void HdRow( in sampler2D Tex, int2 p, int y, int2 vLo, int2 vHi, float4 k, float4 w, inout min16float4 vSum, inout min16float4 vMean )
		{
			min16float4 hk = min16float4( k );
			min16float4 hw = min16float4( w );
			min16float4 t = min16float4( HdTexel( Tex, p + int2( -1, y ), vLo, vHi ) );
			vSum += t * hk.x;
			vMean += t * hw.x;
			t = min16float4( HdTexel( Tex, p + int2( 0, y ), vLo, vHi ) );
			vSum += t * hk.y;
			vMean += t * hw.y;
			t = min16float4( HdTexel( Tex, p + int2( 1, y ), vLo, vHi ) );
			vSum += t * hk.z;
			vMean += t * hw.z;
			t = min16float4( HdTexel( Tex, p + int2( 2, y ), vLo, vHi ) );
			vSum += t * hk.w;
			vMean += t * hw.w;
		}

		// Magnifies. The pixel lies between texel p and the next ones, f = 0..1; vRate: texels per pixel.
		// vNear: brightness of these four, vMin and vMax: their range. Premultiplied.
		float4 HdEnlarge( in sampler2D Tex, int2 p, float2 f, int2 vLo, int2 vHi, float vRate, float4 vNear, float4 vMin, float4 vMax )
		{
			// Where does an edge run? From the brightness of
			//   b c
			// e f g h
			// i j k l
			//   n o
			float b = HdLuma( HdTexel( Tex, p + int2( 0, -1 ), vLo, vHi ) );
			float c = HdLuma( HdTexel( Tex, p + int2( 1, -1 ), vLo, vHi ) );
			float e = HdLuma( HdTexel( Tex, p + int2( -1, 0 ), vLo, vHi ) );
			float h = HdLuma( HdTexel( Tex, p + int2( 2, 0 ), vLo, vHi ) );
			float i = HdLuma( HdTexel( Tex, p + int2( -1, 1 ), vLo, vHi ) );
			float l = HdLuma( HdTexel( Tex, p + int2( 2, 1 ), vLo, vHi ) );
			float n = HdLuma( HdTexel( Tex, p + int2( 0, 2 ), vLo, vHi ) );
			float o = HdLuma( HdTexel( Tex, p + int2( 1, 2 ), vLo, vHi ) );
			// left, right, above and below of each of the four in the middle
			float4 vLeft = float4( e, vNear.x, i, vNear.z );
			float4 vRight = float4( vNear.y, h, vNear.w, l );
			float4 vAbove = float4( b, c, vNear.xy );
			float4 vBelow = float4( vNear.zw, n, o );
			float4 gx = vRight - vLeft;
			float4 gy = vBelow - vAbove;
			float4 qx = saturate( abs( gx ) / max( max( abs( vRight - vNear ), abs( vNear - vLeft ) ), 0.05 ) );
			float4 qy = saturate( abs( gy ) / max( max( abs( vBelow - vNear ), abs( vNear - vAbove ) ), 0.05 ) );
			float4 vPlace = float4( 1 - f.x, f.x, 1 - f.x, f.x ) * float4( 1 - f.yy, f.yy );
			float3 vDir = float3( dot( gx, vPlace ), dot( gy, vPlace ), dot( qx * qx + qy * qy, vPlace ) );
			float3 vTensor = float3( dot( gx * gx, vPlace ), dot( gy * gy, vPlace ), dot( gx * gy, vPlace ) );
			float vNorm = dot( vDir.xy, vDir.xy );
			float2 d = vNorm < 0.00003 ? float2( 1, 0 ) : vDir.xy * rsqrt( max( vNorm, 0.00003 ) );
			float vCoherence = sqrt( ( vTensor.x - vTensor.y ) * ( vTensor.x - vTensor.y ) + 4.0 * vTensor.z * vTensor.z ) / max( vTensor.x + vTensor.y, 0.000001 );
			vCoherence = smoothstep( 0.7, 0.98, vCoherence );						// 1 = one clear edge, 0 = corner
			float vEdge = vDir.z * 0.5;
			vEdge *= vEdge * vCoherence;
			float vSlant = smoothstep( 0.08, 0.3, min( abs( d.x ), abs( d.y ) ) ) * vCoherence;

			// Weights along the edge: a round kernel, stretched in the direction of d. The squared distance of a texel x, y away is
			// x * ( x * vForm.x + y * vForm.y ) + y * y * vForm.z. The four corners do not count.
			float4 x = float4( -1, 0, 1, 2 ) - f.x;
			float4 y = float4( -1, 0, 1, 2 ) - f.y;
			float2 vLen = float2( 1.0 + ( 1.0 / max( abs( d.x ), abs( d.y ) ) - 1.0 ) * vEdge, 1.0 - 0.5 * vEdge );
			vLen *= vLen;
			float vLob = 0.5 - 0.29 * vEdge;
			float3 vForm = float3( dot( vLen, d * d ), 2.0 * d.x * d.y * ( vLen.x - vLen.y ), dot( vLen, d.yx * d.yx ) );

			float4 kx;
			float4 ky;
			float4 wx;
			float4 wy;
			HdWeights( f.x, kx, wx );
			HdWeights( f.y, ky, wy );
			ky *= 1.0 - vSlant;
			// Reading the texels again is cheaper than remembering them: every pixel of a sprite, plain or not, gets the room that the hungriest place
			// needs, and then fewer fit into the card at a time. This is always 0, but the compiler cannot know and does not join the readings.
			p += min( vHi.x, 0 );
			float vPart = 0;
			[loop] for ( int q = 0; q < 4; ++q )
				vPart += dot( HdTap( x * ( x * vForm.x + y[q] * vForm.y ) + y[q] * y[q] * vForm.z, vLob ), q == 0 || q == 3 ? float4( 0, 1, 1, 0 ) : float4( 1, 1, 1, 1 ) );
			vPart = vSlant / vPart;
			min16float4 hSum = min16float4( 0, 0, 0, 0 );
			min16float4 hMean = min16float4( 0, 0, 0, 0 );
			[loop] for ( int r = 0; r < 4; ++r )
			{
				float4 a = HdTap( x * ( x * vForm.x + y[r] * vForm.y ) + y[r] * y[r] * vForm.z, vLob ) * ( r == 0 || r == 3 ? float4( 0, 1, 1, 0 ) : float4( 1, 1, 1, 1 ) );
				HdRow( Tex, p, r - 1, vLo, vHi, kx * ky[r] + a * vPart, wx * wy[r], hSum, hMean );
			}
			float4 vMean = float4( hMean );
			float4 vSum = clamp( float4( hSum ), vMin, vMax );

			// sharpen edges, not gradients or compression noise
			float vContrast = smoothstep( HD_SPRITE_ALIKE, 0.12, HdMost( vMax - vMin ) );
			float4 vDelta = ( vSum - vMean ) * HD_SPRITE_SHARPNESS * vContrast * saturate( ( 1.0 / vRate - 1.0 ) * 4.0 );
			float4 vRoom = vDelta > 0 ? vMax - vSum : vSum - vMin;
			float4 vShare = saturate( vRoom / max( abs( vDelta ), 0.0005 ) );
			float4 vImportance = abs( vDelta ) * float4( 0.5, 1.0, 0.5, 0.7 );
			vSum += vDelta * ( dot( vShare, vImportance ) / max( dot( vImportance, float4( 1, 1, 1, 1 ) ), 0.000001 ) );
			vSum = saturate( clamp( vSum, vMin - 0.02, vMax + 0.02 ) );

			// no colour that none of the four has
			float3 vLow = vMin.rgb;
			float3 vHigh = vMax.rgb;
			[branch] if ( vMin.a < 1.0 )
			{
				vLow = float3( 1, 1, 1 );
				vHigh = float3( 0, 0, 0 );
				[loop] for ( int k = 0; k < 4; ++k )
				{
					float4 t = Tex._Texture.Load( int3( clamp( p + int2( k & 1, k >> 1 ), vLo, vHi ), 0 ) );
					vLow = t.a > 0.02 ? min( vLow, t.rgb ) : vLow;
					vHigh = t.a > 0.02 ? max( vHigh, t.rgb ) : vHigh;
				}
			}
			vSum.rgb = clamp( vSum.rgb, min( vLow, vHigh ) * vSum.a, vHigh * vSum.a );
			return vSum;
		}

		// An icon made by tools/hdicons.py hides a picture of twice the size in the three low bits of its own texels (format: tools/hdhide.py).
		// Each texel stands for four small pixels. They lie on the line from the colour of the texel to that of one neighbour;
		// the low bits tell which neighbour (alpha) and, through this table, where on the line (red, green, blue).
		static const int4 HD_MARK = int4( 229, 314, 454, 89 );		// low bits of the first four texels, the sign of such an icon
		static const uint4 HD_LINES[128] = {
			uint4( 3810321180, 2793710132, 3111296057, 3164694586 ), uint4( 2644217147, 3267444798, 3762789182, 3450423615 ), uint4( 3112338751, 3378550335, 3649984832, 3447290176 ), uint4( 2812050497, 3326522177, 3124740930, 4166868803 ),
			uint4( 2959843651, 2861140036, 2776210245, 2932947782 ), uint4( 2995877446, 2743243846, 2927007302, 3076106567 ), uint4( 2693630792, 2626001224, 2547793995, 2269244491 ), uint4( 2660663372, 2324993100, 2998029645, 2829150541 ),
			uint4( 2542571597, 2991371086, 2705183310, 2543028048 ), uint4( 2223155536, 2557128016, 2943322961, 2575013970 ), uint4( 2791809362, 2608959572, 2426240853, 2776402517 ), uint4( 2442168917, 2846316886, 2441646422, 2658245462 ),
			uint4( 1844658775, 2827058520, 2091875928, 2807539800 ), uint4( 2995087961, 2575795801, 2391575641, 2593682266 ), uint4( 2123535962, 2457638746, 1936874844, 2458878812 ), uint4( 2806494812, 2847881566, 2174126430, 2494259295 ),
			uint4( 2390390367, 2442361695, 2019261791, 2374535775 ), uint4( 2407763807, 1805229407, 2690621791, 2574227552 ), uint4( 2661180001, 2341178209, 2762494050, 2324661602 ), uint4( 2507772002, 2255649381, 2858911333, 2607127141 ),
			uint4( 2575988070, 2357887846, 2273937510, 2523894118 ), uint4( 2543282280, 2340842344, 2492756328, 2224258920 ), uint4( 2424342120, 2323941992, 2356777064, 2672733032 ), uint4( 2324005737, 2240318825, 2322309481, 2378711146 ),
			uint4( 2391767402, 2238155114, 2073005162, 2506856042 ), uint4( 2722084202, 2273806187, 2307491947, 2711187564 ), uint4( 2323614828, 1453235820, 2151862380, 2611041901 ), uint4( 2273935213, 2474410093, 2625012077, 2290321261 ),
			uint4( 2639634797, 2423688046, 2390200430, 2974520942 ), uint4( 2612216687, 2425450351, 2206499951, 2173143407 ), uint4( 2389806447, 2439877231, 2436939375, 2206429808 ), uint4( 1599763824, 2424668016, 1772128112, 2289731696 ),
			uint4( 2088670576, 2523043952, 2275240561, 2408281457 ), uint4( 2256568177, 2424670065, 2623900785, 2039504242 ), uint4( 2492818546, 2509335154, 2273869170, 2239201138 ), uint4( 2323743090, 2655039602, 2157082739, 2069672563 ),
			uint4( 2089052276, 2374922356, 2206433908, 2240120180 ), uint4( 2272560756, 2322959220, 1871548532, 2627294837 ), uint4( 2324329845, 2372898421, 2290711414, 2038923894 ), uint4( 2406977142, 2189523575, 2089191287, 2289535095 ),
			uint4( 2594523512, 2292342136, 2155511928, 2206106232 ), uint4( 2572197496, 2357229689, 2240117113, 2290645369 ), uint4( 2139062137, 2172813945, 2188871033, 2340390265 ), uint4( 2239858041, 2290517369, 2256111225, 2306443641 ),
			uint4( 2472514937, 2173142138, 2459131771, 2240052091 ), uint4( 2273737851, 2391637115, 2205909627, 2222622075 ), uint4( 2188543867, 2372570235, 1887604859, 2137037691 ), uint4( 2860277116, 1466982780, 2341040508, 2206758012 ),
			uint4( 2206432124, 2223341436, 2021622652, 2206434172 ), uint4( 2256242300, 2306115964, 2238942844, 2071884925 ), uint4( 2591258237, 2189392765, 2172746877, 2223340925 ), uint4( 1989180797, 2021031549, 2389999741, 2189263485 ),
			uint4( 2222818429, 2122221437, 2290059133, 2053867645 ), uint4( 1854638461, 2410497918, 2593934462, 2138930814 ), uint4( 2155904638, 2122219390, 2155708798, 2256568702 ), uint4( 2206172030, 2256307838, 2088405630, 2374854783 ),
			uint4( 2256894335, 2189590143, 2206433151, 2273673087 ), uint4( 2189394559, 2223080575, 2222884735, 1519882111 ), uint4( 2472251519, 1434822271, 2454039167, 1430382463 ), uint4( 2695379072, 2173660288, 2105507200, 2172288896 ),
			uint4( 2139062400, 2021687680, 2189460096, 2189395072 ), uint4( 2322237824, 2036964224, 2390651265, 1988262529 ), uint4( 2239921793, 2206891649, 2206433409, 2088534401 ), uint4( 2172813697, 2189591169, 2255849089, 2104919681 ),
			uint4( 2371850881, 2373489281, 2172746114, 2088926338 ), uint4( 2189589890, 1520795010, 2139258754, 2206171522 ), uint4( 2189197954, 2172551810, 2139062914, 1971552898 ), uint4( 2122613890, 1569559426, 2009285251, 2175292035 ),
			uint4( 2475841411, 2206429827, 1922397059, 2223470979 ), uint4( 2206432387, 2222555267, 2188739203, 2105705091 ), uint4( 2172945027, 2088534915, 2139194243, 2221966467 ), uint4( 2172355715, 2222752899, 2188544643, 2004650627 ),
			uint4( 2405535363, 2505021571, 2392609156, 1973511044 ), uint4( 2156296068, 2072279428, 2105834884, 2121957764 ), uint4( 2189591172, 1970635908, 2054849668, 2105377924 ), uint4( 2138997892, 2055505028, 1751549316, 1904838276 ),
			uint4( 2239858820, 1703774596, 2638258052, 1837395333 ), uint4( 2072345733, 1786347653, 2222490757, 2004714629 ), uint4( 2071692677, 1837401477, 1938130309, 2071430789 ), uint4( 2000863877, 2256891526, 2106421126, 2223273094 ),
			uint4( 2456387206, 2155578502, 2255652230, 2038007430 ), uint4( 2105378438, 1904379526, 1787266950, 2321845126 ), uint4( 2022143879, 2072411015, 2288682631, 2071627911 ), uint4( 1871153287, 2137885319, 2387973511, 2242855816 ),
			uint4( 2241289352, 2441503112, 2290576264, 2005170824 ), uint4( 1938194056, 2255456136, 2004322440, 2237046152 ), uint4( 2307351945, 2156553865, 2122088073, 2105443977 ), uint4( 2038073481, 2321779081, 1970637193, 1887275401 ),
			uint4( 1653115529, 1652006281, 2391824522, 2324455306 ), uint4( 2106028170, 2106228618, 1804173706, 1753778314 ), uint4( 1769901962, 2168762506, 2223728267, 2072736907 ), uint4( 1972008587, 2254801547, 2338164107, 2020511115 ),
			uint4( 2205783179, 1801300107, 2443199628, 1821535372 ), uint4( 1938584204, 1837988236, 2272231052, 1586136972 ), uint4( 2104592524, 1920175244, 1586269324, 2526365837 ), uint4( 2405076109, 2387841421, 1985650829, 2303042957 ),
			uint4( 2039441806, 2273013646, 1687060622, 2137492622 ), uint4( 1987612046, 2420808078, 2292075151, 2375242127 ), uint4( 2220658831, 1535545487, 1435275407, 1084264591 ), uint4( 2123456912, 1922068624, 2456384144, 1618508176 ),
			uint4( 2539355792, 1920958096, 1519290512, 2240960401 ), uint4( 1652657297, 1819185553, 1919979921, 1986368145 ), uint4( 1306541970, 2408011922, 2490656146, 1435274130 ), uint4( 1735823762, 1837528979, 1939105172, 1821535636 ),
			uint4( 1720874388, 1368688788, 1351258772, 1484690580 ), uint4( 2528256661, 2056935573, 1553169557, 1267830421 ), uint4( 2236650645, 2086311317, 2569448341, 1620668566 ), uint4( 1352171670, 2020508310, 2304607382, 2207862167 ),
			uint4( 1801885591, 2173459864, 1754818456, 2072340632 ), uint4( 2108048537, 1569096345, 1100060057, 1684838297 ), uint4( 2185666201, 1251444122, 1317181082, 1872256155 ), uint4( 1317833371, 1874084252, 1654482332, 1901763228 ),
			uint4( 1132699549, 1402631070, 1385136542, 1217106078 ), uint4( 1400020126, 1984276638, 1654611871, 2656464287 ), uint4( 1685292959, 1765783967, 1889750432, 1583586976 ), uint4( 1283690401, 1683400097, 1556038306, 2591705507 ),
			uint4( 1503683235, 1167883683, 1467713443, 1571247780 ), uint4( 1249547685, 1167034022, 1269196456, 916293032 ), uint4( 1065457832, 1465428136, 1081320617, 1350730411 ), uint4( 1403933101, 2104388013, 1250851245, 1116114349 ),
			uint4( 1228917421, 1067414446, 1665835950, 496018350 ), uint4( 1302943919, 1330492080, 1518562993, 1231201457 ), uint4( 1235248562, 1165659570, 1083407027, 1165136821 ), uint4( 1253394871, 1032160697, 1136607930, 980327611 ),
			uint4( 1116239808, 1115064256, 597785537, 1084251075 ), uint4( 1032940996, 1078115524, 1112516806, 778413257 ), uint4( 1164150990, 1149462480, 652222937, 1017071325 ), uint4( 505405152, 1028166629, 1114205161, 1098012145 )
		};

		int4 HdBytes( float4 t )
		{
			return int4( t * 255.0 + 0.5 );
		}

		int HdLow( int4 v )
		{
			return ( v.r & 7 ) + ( v.g & 7 ) * 8 + ( v.b & 7 ) * 64;
		}

		int HdMarkAt( in sampler2D Tex, int x )
		{
			return HdLow( HdBytes( Tex._Texture.Load( int3( x, 0, 0 ) ) ) );
		}

		// the other three of the four marks; the caller has seen the first
		bool HdMarked( in sampler2D Tex )
		{
			return HdMarkAt( Tex, 1 ) == HD_MARK.y && HdMarkAt( Tex, 2 ) == HD_MARK.z && HdMarkAt( Tex, 3 ) == HD_MARK.w;
		}

		// the five high bits of each colour (byte / 8, rounded down), premultiplied
		float4 HdHigh( float4 t )
		{
			t = floor( t * 31.875 + 0.06 );
			t.a /= 31.0;
			return float4( t.rgb * ( t.a / 31.0 ), t.a );
		}

		// where the neighbour of a texel lies, way 0..6: (0,-1) (0,1) (-1,0) (1,0) (-1,-1) (1,-1) (-1,1); two bits for each, plus 1
		int2 HdNear( int nWay )
		{
			return ( int2( 0x885, 0x2058 ) >> ( nWay * 2 ) & 3 ) - 1;
		}

		uint HdLine( int i )
		{
			uint4 n = HD_LINES[i >> 2];
			n.xy = ( i & 2 ) != 0 ? n.zw : n.xy;
			return ( i & 1 ) != 0 ? n.y : n.x;
		}

		// The four small pixels of a texel, each times its weight. w: left top, right top, left bottom, right bottom. Premultiplied
		min16float4 HdParts( in sampler2D Tex, int2 p, float4 w )
		{
			float4 t = Tex._Texture.Load( int3( p, 0 ) );
			int4 v = HdBytes( t );
			int nWay = v.a & 7;
			min16float4 c = min16float4( HdHigh( t ) );
			min16float4 s = min16float4( 0, 0, 0, 0 );
			min16float4 d = min16float4( 0, 0, 0, 0 );
			if ( nWay == 7 || v.a < 8 )		// four alike, all eight bits are colour; or nothing here at all
				c.rgb = min16float3( t.rgb ) * c.a;
			else
			{
				uint n = HdLine( HdLow( v ) );
				s = min16float4( float4( uint4( n, n >> 8, n >> 16, n >> 24 ) & 255 ) / 64.0 - 2.0 );
				d = c - min16float4( HdHigh( Tex._Texture.Load( int3( p + HdNear( nWay ), 0 ) ) ) );
			}
			min16float4 h = min16float4( w );
			return saturate( c + s.x * d ) * h.x + saturate( c + s.y * d ) * h.y + saturate( c + s.z * d ) * h.z + saturate( c + s.w * d ) * h.w;
		}

		// A texel as a whole, for the outer ones. Their weight is so small that the low bits, which are no colour, do not matter
		min16float4 HdWhole( in sampler2D Tex, int2 p, float w )
		{
			float4 t = Tex._Texture.Load( int3( p, 0 ) );
			return min16float4( float4( t.rgb * t.a, t.a ) * w );
		}

		float4 HdCubic( float4 t )
		{
			t = abs( t );
			return t < 1.0 ? ( 1.5 * t - 2.5 ) * t * t + 1.0 : t < 2.0 ? ( ( 2.5 - 0.5 * t ) * t - 4.0 ) * t + 2.0 : 0.0;
		}

		// Four texels in a row, each times its weight. Loops read 4x4 texels in each round: with a single one most of the time goes into waiting for it
		float4 HdFour( in sampler2D Tex, int x, int y, int2 vLo, int2 vHi, float4 w )
		{
			return HdTexel( Tex, int2( x, y ), vLo, vHi ) * w.x + HdTexel( Tex, int2( x + 1, y ), vLo, vHi ) * w.y
				+ HdTexel( Tex, int2( x + 2, y ), vLo, vHi ) * w.z + HdTexel( Tex, int2( x + 3, y ), vLo, vHi ) * w.w;
		}

		// Weights of the two small pixels (a, b) of three texels in a row, n: where they lie along this axis. Beyond the edge of the picture the outermost one is repeated
		void HdPairs( int3 n, int nLo, int nHi, float vPos, float vStep, out float3 a, out float3 b )
		{
			float3 q = n * 2.0 - vPos;
			a = HdCubic( q.xyzz / vStep ).xyz;
			b = HdCubic( ( q.xyzz + 1.0 ) / vStep ).xyz;
			float3 vBoth = a + b;
			a = n > nHi ? 0.0 : n < nLo ? vBoth : a;
			b = n < nLo ? 0.0 : n > nHi ? vBoth : b;
		}

		// weight of a texel as a whole, across for column n.x and down for row n.y
		float2 HdBoth( int2 n, float2 vPos, float2 vStep )
		{
			float4 w = HdCubic( ( n.xyxy * 2.0 + float4( 0, 0, 1, 1 ) - vPos.xyxy ) / vStep.xyxy );
			return w.xy + w.zw;
		}

		// a column and a row of three texels beside the nine, at p, and the one in the corner between them; w: their weights, u, v: those of the nine
		min16float4 HdSide( in sampler2D Tex, int2 p, int3 x, int3 y, float2 w, float3 u, float3 v )
		{
			min16float4 vSum = HdWhole( Tex, p, w.x * w.y );
			[loop] for ( int t = 0; t < 3; ++t )
				vSum += HdWhole( Tex, int2( p.x, y[t] ), w.x * v[t] ) + HdWhole( Tex, int2( x[t], p.y ), u[t] * w.y );
			return vSum;
		}

		// Draws the hidden picture. vPos: place in it; vStep: its small pixels per pixel on the screen, 1..5. Premultiplied.
		// Catmull-Rom, widened when the picture is reduced. Only the nine texels around the pixel are taken apart, the others count as a whole:
		// more than twice as fast. How far the worst pixel of all icons is from the exact result, in steps of 255: 4 below a vStep of 1.35, 9 below 1.75,
		// 16 below 3, 18 above. bOuter: a constant, false for a picture that is never drawn at less than two thirds of its size.
		float4 HdBig( in sampler2D Tex, float2 vPos, float2 vStep, int2 vLo, int2 vHi, bool bOuter )
		{
			float vMost = max( vStep.x, vStep.y );
			float2 vNext = round( vPos );
			float2 vOff = abs( vPos - vNext );
			int2 m = int2( floor( vPos * 0.5 + 0.25 ) );		// the texel under the pixel
			int3 x = clamp( m.x + int3( -1, 0, 1 ), vLo.x, vHi.x );
			int3 y = clamp( m.y + int3( -1, 0, 1 ), vLo.y, vHi.y );
			min16float4 vSum = min16float4( 0, 0, 0, 0 );
			[branch] if ( vMost < 1.002 && max( vOff.x, vOff.y ) < 0.004 )
			{
				// a small pixel for a pixel of the screen: no need to filter
				int2 n = clamp( int2( vNext ), vLo * 2, vHi * 2 + 1 );
				float2 a = ( n.x & 1 ) != 0 ? float2( 0, 1 ) : float2( 1, 0 );
				return float4( HdParts( Tex, n >> 1, ( n.y & 1 ) != 0 ? float4( 0, 0, a ) : float4( a, 0, 0 ) ) );
			}

			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			float2 vLeft = float2( m ) / vSize;
			float2 vRight = float2( m + 1 ) / vSize;
			// nothing to compute where all nine are empty: the others weigh nothing or less than nothing
			float vAny = vMost > 2.5 ? 1.0 : tex2Dlod0( Tex, vLeft ).a + tex2Dlod0( Tex, vRight ).a + tex2Dlod0( Tex, float2( vLeft.x, vRight.y ) ).a + tex2Dlod0( Tex, float2( vRight.x, vLeft.y ) ).a;
			[branch] if ( vAny <= 0.0 )
				return float4( 0, 0, 0, 0 );

			// weights of the left and right, upper and lower small pixels of the nine
			float3 l;
			float3 r;
			float3 t;
			float3 b;
			HdPairs( m.x + int3( -1, 0, 1 ), vLo.x, vHi.x, vPos.x, vStep.x, l, r );
			HdPairs( m.y + int3( -1, 0, 1 ), vLo.y, vHi.y, vPos.y, vStep.y, t, b );
			float3 u = l + r;
			float3 v = t + b;
			float2 vWeight = float2( dot( u, float3( 1, 1, 1 ) ), dot( v, float3( 1, 1, 1 ) ) );		// across, down
			[branch] if ( bOuter && vMost > 3.0 )
			{
				// drawn at less than two thirds of its size: all others that count
				int2 vFirst = int2( ceil( vPos - 2.0 * vStep ) ) >> 1;
				int2 vLast = int2( floor( vPos + 2.0 * vStep ) ) >> 1;
				float4 vOuter = float4( 0, 0, 0, 0 );
				vWeight = float2( 0, 0 );
				[loop] for ( int j = vFirst.y; j <= vLast.y; j += 4 )
				{
					float4 q = float4( j, j + 1, j + 2, j + 3 ) * 2.0 - vPos.y;
					float4 vDown = HdCubic( q / vStep.y ) + HdCubic( ( q + 1.0 ) / vStep.y );
					vWeight.y += dot( vDown, float4( 1, 1, 1, 1 ) );
					vWeight.x = 0;
					[loop] for ( int i = vFirst.x; i <= vLast.x; i += 4 )
					{
						q = float4( i, i + 1, i + 2, i + 3 ) * 2.0 - vPos.x;
						float4 vAcross = HdCubic( q / vStep.x ) + HdCubic( ( q + 1.0 ) / vStep.x );
						vWeight.x += dot( vAcross, float4( 1, 1, 1, 1 ) );
						[loop] for ( int k = 0; k < 4; ++k )
							vOuter += HdFour( Tex, i, j + k, vLo, vHi, abs( j + k - m.y ) < 2 && abs( int4( i, i + 1, i + 2, i + 3 ) - m.x ) < 2 ? 0.0 : vAcross * vDown[k] );
					}
				}
				vSum = min16float4( vOuter );
			}
			else
			{
				[branch] if ( vMost > 1.35 )
				{
					// drawn at less than one and a half: one more row and column, on the side where the pixel lies
					int2 q = vPos * 0.5 - 0.25 > float2( m ) ? int2( 1, 1 ) : int2( -1, -1 );
					int2 n = m + q * 2;
					int2 o = m - q * 2;
					float2 i = HdBoth( n, vPos, vStep );
					float2 j = float2( 0, 0 );
					[branch] if ( vMost > 1.75 )
					{
						// at less than 1.15 also on the other sides. What lies even further out counts with the last ones that are there
						i += HdBoth( n + q, vPos, vStep );
						j = HdBoth( o, vPos, vStep ) + HdBoth( o - q, vPos, vStep );
						n = clamp( n, vLo, vHi );
						o = clamp( o, vLo, vHi );
						vSum = HdSide( Tex, o, x, y, j, u, v ) + HdWhole( Tex, int2( o.x, n.y ), j.x * i.y ) + HdWhole( Tex, int2( n.x, o.y ), i.x * j.y );
					}
					vSum += HdSide( Tex, clamp( n, vLo, vHi ), x, y, i, u, v );
					vWeight += i + j;
				}
			}
			[loop] for ( int k = 0; k < 3; ++k )
				vSum += HdParts( Tex, int2( x.x, y[k] ), float4( l.x, r.x, l.x, r.x ) * float4( t[k], t[k], b[k], b[k] ) )
					+ HdParts( Tex, int2( x.y, y[k] ), float4( l.y, r.y, l.y, r.y ) * float4( t[k], t[k], b[k], b[k] ) )
					+ HdParts( Tex, int2( x.z, y[k] ), float4( l.z, r.z, l.z, r.z ) * float4( t[k], t[k], b[k], b[k] ) );
			return saturate( float4( vSum ) / ( vWeight.x * vWeight.y ) );
		}

		// What HdBig or HdParts found -> what the game blends with
		float4 HdFound( float4 c )
		{
			c.a = HdMost( c );
			return c.a > 0.004 ? float4( c.rgb / c.a, c.a ) : float4( 0, 0, 0, 0 );
		}

		// The part of the texture a sprite may use: all of it, or the current frame of a horizontal sprite sheet
		void HdBounds( float2 vSize, float2 vUV, float2 vLocal, float2 vFrame, inout int2 vLo, inout int2 vHi )
		{
			float nFrames = round( 1.0 / max( vFrame.x, 0.001 ) );
			if ( nFrames > 1.5 && abs( nFrames * vFrame.x - 1.0 ) < 0.02 && abs( vFrame.y - 1.0 ) < 0.02 )
			{
				float vWidth = vSize.x / nFrames;
				float vIndex = round( ( vUV.x - vLocal.x * vFrame.x ) * nFrames );
				vLo.x = int( vIndex * vWidth + 0.5 );
				vHi.x = int( ( vIndex + 1.0 ) * vWidth + 0.5 ) - 1;
			}
		}

		// One pixel of a sprite. vColor: what the card itself reads there; vDx, vDy: change of vUV to the next pixel; vLocal: see HdSprite; vWhole: its change.
		// bHidden: a constant, false for a texture that never hides a second picture: much less to compile
		float4 HdDraw( in sampler2D Tex, float4 vColor, float2 vUV, float2 vLocal, float2 vDx, float2 vDy, float2 vWhole, bool bHidden )
		{
			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			float2 vStep = abs( vDx ) + abs( vDy );
			int2 vLo = int2( 0, 0 );
			int2 vHi = int2( vSize ) - 1;
			[branch] if ( vStep.x < 0.7 * vWhole.x )
				HdBounds( vSize, vUV, vLocal, vStep / max( vWhole, 0.0000001 ), vLo, vHi );
			vDx *= vSize;
			vDy *= vSize;
			vStep *= vSize * 2.0;		// small pixels of a hidden picture per pixel on the screen
			float vRate = max( dot( vDx, vDx ), dot( vDy, vDy ) );		// texels per pixel, squared
			bool bEnlarge = vRate <= 0.98 * 0.98 && vRate >= 0.12 * 0.12;
			bool bMark = bHidden && max( vStep.x, vStep.y ) < 5.0 && HdMarkAt( Tex, 0 ) == HD_MARK.x;
			float2 vPos = vUV * vSize - 0.5;
			int2 p = int2( floor( vPos ) );
			float2 f = vPos - floor( vPos );
			float4 a = HdTexel( Tex, p, vLo, vHi );
			float4 b = HdTexel( Tex, p + int2( 1, 0 ), vLo, vHi );
			float4 c = HdTexel( Tex, p + int2( 0, 1 ), vLo, vHi );
			float4 d = HdTexel( Tex, p + int2( 1, 1 ), vLo, vHi );
			// The result never leaves the range of the four nearest texels. Where they are alike there is nothing to gain:
			// vColor will do, except at the rim, where the card reads beyond the frame or the texture.
			float4 vMin = min( min( a, b ), min( c, d ) );
			float4 vMax = max( max( a, b ), max( c, d ) );
			bool bAlike = HdMost( vMax - vMin ) <= HD_SPRITE_ALIKE;
			bool bRim = min( p.x - vLo.x, p.y - vLo.y ) < 0 || min( vHi.x - p.x, vHi.y - p.y ) < 1;
			[branch] if ( bMark || bEnlarge && ( bRim || !bAlike ) )
			{
				[branch] if ( bMark )
					bMark = HdMarked( Tex );
				[branch] if ( bMark )
					vColor = HdFound( HdBig( Tex, vUV * vSize * 2.0 - 0.5, max( vStep, 1.0 ), vLo, vHi, true ) );
				else
				{
					[branch] if ( bEnlarge )
					{
						float4 vSprite = lerp( lerp( a, b, f.x ), lerp( c, d, f.x ), f.y );
						[branch] if ( !bAlike )
							vSprite = HdEnlarge( Tex, p, f, vLo, vHi, sqrt( vRate ), float4( HdLuma( a ), HdLuma( b ), HdLuma( c ), HdLuma( d ) ), vMin, vMax );
						vColor = HdStraight( vSprite, vColor.rgb );
					}
				}
			}
			return vColor;
		}
	#endif

		// vLocal: 0 at the left/top of the quad, 1 elsewhere; tells which frame of a sprite sheet is being drawn
		float4 HdSprite( in sampler2D Tex, float2 vUV, float2 vLocal )
		{
			float4 vColor = tex2D( Tex, vUV );
	#ifdef PDX_DIRECTX_11
			vColor = HdDraw( Tex, vColor, vUV, vLocal, ddx( vUV ), ddy( vUV ), abs( ddx( vLocal ) ) + abs( ddy( vLocal ) ), true );
	#endif
			return vColor;
		}
	#endif	// HD_SPRITE_CORE

		// the same for a single picture that hides no other one: mask and pattern of a flag
		float4 HdPicture( in sampler2D Tex, float2 vUV )
		{
			float4 vColor = tex2D( Tex, vUV );
	#ifdef PDX_DIRECTX_11
			vColor = HdDraw( Tex, vColor, vUV, vUV, ddx( vUV ), ddy( vUV ), float2( 0, 0 ), false );
	#endif
			return vColor;
		}

		// The emblem of a flag comes from a texture without mipmaps that is often larger than it is drawn: reduce it properly.
		float4 HdEmblem( in sampler2D Tex, float2 vUV )
		{
			float4 vColor = tex2D( Tex, vUV );
	#ifdef PDX_DIRECTX_11
			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			float2 vDx = ddx( vUV );
			float2 vDy = ddy( vUV );
			float2 vStep = ( abs( vDx ) + abs( vDy ) ) * vSize;		// texels per pixel
			float vMost = max( vStep.x, vStep.y );
			[branch] if ( min( vUV.x, vUV.y ) >= 0.0 && max( vUV.x, vUV.y ) <= 1.0 )
			{
				[branch] if ( vMost > 1.02 && vMost < 8.0 )
				{
					vStep = max( vStep, 1.0 );
					float2 vPos = vUV * vSize - 0.5;
					int2 vFirst = int2( ceil( vPos - 2.0 * vStep ) );
					int2 vLast = int2( floor( vPos + 2.0 * vStep ) );
					int2 vHi = int2( vSize ) - 1;
					float4 vSum = float4( 0, 0, 0, 0 );
					float vWeight = 0;
					[loop] for ( int y = vFirst.y; y <= vLast.y; y += 4 )
					{
						float4 v = HdCubic( ( float4( y, y + 1, y + 2, y + 3 ) - vPos.y ) / vStep.y );		// 0 beyond the last
						[loop] for ( int x = vFirst.x; x <= vLast.x; x += 4 )
						{
							float4 u = HdCubic( ( float4( x, x + 1, x + 2, x + 3 ) - vPos.x ) / vStep.x );
							[loop] for ( int k = 0; k < 4; ++k )
								vSum += HdFour( Tex, x, y + k, int2( 0, 0 ), vHi, u * v[k] );
							vWeight += dot( u, float4( 1, 1, 1, 1 ) ) * dot( v, float4( 1, 1, 1, 1 ) );
						}
					}
					vSum /= vWeight;
					vColor = vSum.a > 0.002 ? float4( saturate( vSum.rgb / vSum.a ), saturate( vSum.a ) ) : float4( 0, 0, 0, 0 );
				}
				else
					vColor = HdDraw( Tex, vColor, vUV, vUV, vDx, vDy, float2( 0, 0 ), false );
			}
	#endif
			return vColor;
		}

		// One layer of the landscape and city of a colony, or of the room behind a portrait (made by tools/hdscene.py). Up to eleven lie on top
		// of each other and most of each is empty, so what is empty leaves first. The rest is written so that it needs little room: every pixel gets
		// as much as the hungriest place in here, and the more it is, the fewer fit into the card at a time. HdEnlarge would cost a third more.
		float4 HdLayer( in sampler2D Tex, float2 vUV )
		{
			float4 vColor = tex2D( Tex, vUV );
	#ifdef PDX_DIRECTX_11
			float2 vStep = abs( ddx( vUV ) ) + abs( ddy( vUV ) );
			[branch] if ( vColor.a > 0.0 )
			{
				float2 vSize;
				Tex._Texture.GetDimensions( vSize.x, vSize.y );
				vStep *= vSize * 2.0;
				float2 vPos = vUV * vSize * 2.0 - 0.5;
				int2 vHi = int2( vSize ) - 1;
				float vMost = max( vStep.x, vStep.y );
				[branch] if ( vMost < 5.0 && HdMarkAt( Tex, 0 ) == HD_MARK.x && HdMarked( Tex ) )
				{
					vColor = HdFound( HdBig( Tex, vPos, max( vStep, 1.0 ), int2( 0, 0 ), vHi, false ) );
				}
				else
				{
					[branch] if ( vMost < 1.96 )
					{
						// A layer without a hidden picture, from another mod: magnified with a cubic filter and sharpened, within the range of the four nearest texels
						vPos = vPos * 0.5 - 0.25;
						int2 p = int2( floor( vPos ) );
						vPos -= floor( vPos );
						float4 kx;
						float4 ky;
						float4 wx;
						float4 wy;
						HdWeights( vPos.x, kx, wx );
						HdWeights( vPos.y, ky, wy );
						float4 vSum = float4( 0, 0, 0, 0 );
						float4 vMean = float4( 0, 0, 0, 0 );
						float4 vMin = float4( 1, 1, 1, 1 );
						float4 vMax = float4( 0, 0, 0, 0 );
						int nTo = min( vHi.x, 0 ) + 2;		// always 2, but the compiler cannot know: it would read all rows at once and need room for them
						[loop] for ( int y = -1; y <= nTo; ++y )
						{
							float4 a = HdTexel( Tex, p + int2( -1, y ), int2( 0, 0 ), vHi );
							float4 b = HdTexel( Tex, p + int2( 0, y ), int2( 0, 0 ), vHi );
							float4 c = HdTexel( Tex, p + int2( 1, y ), int2( 0, 0 ), vHi );
							float4 d = HdTexel( Tex, p + int2( 2, y ), int2( 0, 0 ), vHi );
							vSum += ( a * kx.x + b * kx.y + c * kx.z + d * kx.w ) * ky[y + 1];
							vMean += ( a * wx.x + b * wx.y + c * wx.z + d * wx.w ) * wy[y + 1];
							bool bNear = y == 0 || y == 1;
							vMin = bNear ? min( vMin, min( b, c ) ) : vMin;
							vMax = bNear ? max( vMax, max( b, c ) ) : vMax;
						}
						vSum = clamp( vSum, vMin, vMax );
						vSum = clamp( vSum + ( vSum - vMean ) * HD_SPRITE_SHARPNESS * smoothstep( HD_SPRITE_ALIKE, 0.12, HdMost( vMax - vMin ) ), vMin, vMax );
						vColor = HdStraight( vSum, vColor.rgb );
					}
				}
			}
	#endif
			return vColor;
		}
	]]
}
